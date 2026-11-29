"""Full Mini App Visual Editor API + Broadcast draft/history helpers (Sections 4 & 7).

Stores editable screen/block configurations durably in AppSetting with
draft -> preview -> publish workflow and AuditLog revision history.
Also provides server-side broadcast draft autosave and campaign history.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session, get_settings
from app.api.v1.admin_executive_export import require_admin
from app.config import Settings
from app.database.models import AppSetting, AuditLog, Broadcast, User
from app.database.system_models import NotificationDelivery
from app.services.audit_service import audit
from app.services.authorization_service import is_full_admin

router = APIRouter(tags=["miniapp-editor-and-broadcasts"])

PUBLISHED_KEY = "miniapp:editor:published"
DRAFT_KEY = "miniapp:editor:draft"
BROADCAST_DRAFT_PREFIX = "admin:broadcast:draft:"


def default_screens() -> list[dict[str, Any]]:
    """Catalog of every real participant screen in the Mini App."""
    return [
        {
            "key": "orbit",
            "title": "Орбита (главный экран)",
            "route": "#/home",
            "entity_action": "events",
            "blocks": [
                {"id": "orbit_hero", "title": "Твоя орбита", "subtitle": "Центр возможностей ЭРА", "body": "", "cta_label": "Афиша", "cta_link": "#/events", "image_url": "", "visible": True, "order": 1},
                {"id": "orbit_next", "title": "Ближайшие шаги", "subtitle": "Задачи и мероприятия", "body": "", "cta_label": "Открыть задачи", "cta_link": "#/tasks", "image_url": "", "visible": True, "order": 2},
            ],
        },
        {
            "key": "list",
            "title": "Режим списка (главный экран)",
            "route": "#/home",
            "entity_action": "tasks",
            "blocks": [
                {"id": "list_header", "title": "Главное сегодня", "subtitle": "События, задачи и проекты", "body": "", "cta_label": "Мои задачи", "cta_link": "#/tasks", "image_url": "", "visible": True, "order": 1},
            ],
        },
        {
            "key": "events",
            "title": "Афиша мероприятий",
            "route": "#/events",
            "entity_action": "events",
            "blocks": [
                {"id": "events_banner", "title": "Афиша ЭРА", "subtitle": "Ближайшие встречи, форумы и воркшопы", "body": "", "cta_label": "Мои записи", "cta_link": "#/events/mine", "image_url": "", "visible": True, "order": 1},
            ],
        },
        {
            "key": "projects",
            "title": "Проекты",
            "route": "#/projects",
            "entity_action": "projects",
            "blocks": [
                {"id": "projects_intro", "title": "Проекты сообщества", "subtitle": "Инициативы, команды и роли", "body": "", "cta_label": "Создать проект", "cta_link": "#/projects", "image_url": "", "visible": True, "order": 1},
            ],
        },
        {
            "key": "tasks",
            "title": "Задачи",
            "route": "#/tasks",
            "entity_action": "tasks",
            "blocks": [
                {"id": "tasks_intro", "title": "Задачи и миссии", "subtitle": "Бери задачи и получай баллы", "body": "", "cta_label": "Доступные", "cta_link": "#/tasks", "image_url": "", "visible": True, "order": 1},
            ],
        },
        {
            "key": "discover",
            "title": "Открытия",
            "route": "#/discover",
            "entity_action": "points",
            "blocks": [
                {"id": "discover_intro", "title": "Открытия ЭРА", "subtitle": "Возможности, литература, игры, медиа и рейтинг", "body": "", "cta_label": "Возможности", "cta_link": "#/opportunities", "image_url": "", "visible": True, "order": 1},
            ],
        },
        {
            "key": "profile",
            "title": "Профиль («Я»)",
            "route": "#/profile",
            "entity_action": "points",
            "blocks": [
                {"id": "profile_header", "title": "Профиль участника", "subtitle": "Статус, баллы и настройки", "body": "", "cta_label": "Мой вектор", "cta_link": "#/development", "image_url": "", "visible": True, "order": 1},
            ],
        },
        {
            "key": "portfolio",
            "title": "Портфолио и сертификаты",
            "route": "#/profile",
            "entity_action": "certificates",
            "blocks": [
                {"id": "portfolio_hero", "title": "Моё портфолио", "subtitle": "Всё, что ты сделал. Всё, что можешь показать.", "body": "", "cta_label": "Отправить PDF в Telegram", "cta_link": "", "image_url": "", "visible": True, "order": 1},
            ],
        },
    ]


def _require_full_admin(
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> User:
    if not is_full_admin(user, settings, user.telegram_id):
        raise HTTPException(status_code=403, detail="admin_access_required")
    return user


def _validate_url(url: str) -> str:
    clean = (url or "").strip()
    if not clean:
        return ""
    if clean.startswith(("#/", "/", "https://", "http://")):
        return clean[:500]
    raise HTTPException(status_code=422, detail="invalid_editor_url")


class EditableBlockIn(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    title: str = Field(default="", max_length=200)
    subtitle: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=2000)
    cta_label: str = Field(default="", max_length=80)
    cta_link: str = Field(default="", max_length=500)
    image_url: str = Field(default="", max_length=500)
    visible: bool = True
    order: int = Field(default=1, ge=0, le=100)


class ScreenConfigPatchIn(BaseModel):
    screen_key: str = Field(min_length=1, max_length=40)
    blocks: list[EditableBlockIn] = Field(max_length=25)


async def _load_setting_screens(session: AsyncSession, key: str) -> list[dict[str, Any]]:
    row = await session.scalar(select(AppSetting).where(AppSetting.key == key))
    if row is not None and isinstance(row.value, dict) and isinstance(row.value.get("screens"), list):
        return copy.deepcopy(row.value["screens"])
    return default_screens()


async def _save_setting(session: AsyncSession, key: str, value: dict[str, Any], actor_id: int) -> None:
    row = await session.scalar(select(AppSetting).where(AppSetting.key == key).with_for_update())
    if row is None:
        session.add(AppSetting(key=key, value=value, updated_by=actor_id))
    else:
        row.value = value
        row.updated_by = actor_id
    await session.flush()


@router.get("/miniapp-config")
async def read_published_miniapp_config(
    _user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    screens = await _load_setting_screens(session, PUBLISHED_KEY)
    return {"screens": screens}


@router.get("/admin/miniapp-editor")
async def read_miniapp_editor_state(
    _admin: User = Depends(_require_full_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    published = await _load_setting_screens(session, PUBLISHED_KEY)
    draft_row = await session.scalar(select(AppSetting).where(AppSetting.key == DRAFT_KEY))
    draft = (
        copy.deepcopy(draft_row.value["screens"])
        if draft_row is not None and isinstance(draft_row.value, dict) and isinstance(draft_row.value.get("screens"), list)
        else copy.deepcopy(published)
    )
    history_rows = (
        await session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == "miniapp_editor")
            .order_by(AuditLog.id.desc())
            .limit(20)
        )
    ).all()
    return {
        "published": published,
        "draft": draft,
        "has_unpublished_changes": draft != published,
        "history": [
            {
                "id": h.id,
                "action": h.action,
                "actor_id": h.actor_id,
                "at": h.created_at.isoformat() if h.created_at else None,
                "details": h.new_value or {},
            }
            for h in history_rows
        ],
    }


@router.put("/admin/miniapp-editor/draft")
async def save_miniapp_editor_draft(
    payload: ScreenConfigPatchIn,
    admin: User = Depends(_require_full_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    published = await _load_setting_screens(session, PUBLISHED_KEY)
    draft_row = await session.scalar(select(AppSetting).where(AppSetting.key == DRAFT_KEY))
    screens = (
        copy.deepcopy(draft_row.value["screens"])
        if draft_row is not None and isinstance(draft_row.value, dict) and isinstance(draft_row.value.get("screens"), list)
        else copy.deepcopy(published)
    )
    target = next((s for s in screens if s.get("key") == payload.screen_key), None)
    if target is None:
        raise HTTPException(status_code=404, detail="screen_not_found")
    normalized_blocks = []
    for block in sorted(payload.blocks, key=lambda b: b.order):
        normalized_blocks.append({
            "id": block.id,
            "title": block.title.strip(),
            "subtitle": block.subtitle.strip(),
            "body": block.body.strip(),
            "cta_label": block.cta_label.strip(),
            "cta_link": _validate_url(block.cta_link),
            "image_url": _validate_url(block.image_url),
            "visible": bool(block.visible),
            "order": int(block.order),
        })
    target["blocks"] = normalized_blocks
    await _save_setting(
        session,
        DRAFT_KEY,
        {"screens": screens, "updated_at": datetime.now(timezone.utc).isoformat()},
        admin.id,
    )
    await audit(
        session,
        actor_id=admin.id,
        action="miniapp.editor_draft_saved",
        entity_type="miniapp_editor",
        entity_id=0,
        new_value={"screen_key": payload.screen_key, "blocks_count": len(normalized_blocks)},
    )
    await session.commit()
    return {"draft": screens, "has_unpublished_changes": screens != published}


@router.post("/admin/miniapp-editor/publish")
async def publish_miniapp_editor_draft(
    admin: User = Depends(_require_full_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    draft = await _load_setting_screens(session, DRAFT_KEY)
    now_iso = datetime.now(timezone.utc).isoformat()
    await _save_setting(session, PUBLISHED_KEY, {"screens": draft, "published_at": now_iso}, admin.id)
    await audit(
        session,
        actor_id=admin.id,
        action="miniapp.editor_published",
        entity_type="miniapp_editor",
        entity_id=0,
        new_value={"screens_count": len(draft), "published_at": now_iso},
    )
    await session.commit()
    return {"published": draft, "has_unpublished_changes": False}


# ---------------------------------------------------------------------------
# Section 4: Broadcast draft autosave + history
# ---------------------------------------------------------------------------


class BroadcastDraftIn(BaseModel):
    mode: str = Field(default="personal", max_length=24)
    audience: str = Field(default="all", max_length=32)
    filter_value: str = Field(default="", max_length=120)
    chat_key: str = Field(default="general", max_length=32)
    text: str = Field(default="", max_length=4000)
    event_id: int | None = None
    scheduled_at: str | None = Field(default=None, max_length=64)


@router.get("/admin/broadcast/draft")
async def read_broadcast_draft(
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    row = await session.scalar(select(AppSetting).where(AppSetting.key == f"{BROADCAST_DRAFT_PREFIX}{admin.id}"))
    if row is None or not isinstance(row.value, dict):
        return {"draft": None}
    return {"draft": row.value}


@router.put("/admin/broadcast/draft")
async def save_broadcast_draft(
    payload: BroadcastDraftIn,
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    data = {**payload.model_dump(), "updated_at": datetime.now(timezone.utc).isoformat()}
    await _save_setting(session, f"{BROADCAST_DRAFT_PREFIX}{admin.id}", data, admin.id)
    await session.commit()
    return {"draft": data}


@router.get("/admin/broadcast/history")
async def read_broadcast_history(
    _admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> list[dict[str, Any]]:
    rows = (
        await session.scalars(select(Broadcast).order_by(Broadcast.id.desc()).limit(30))
    ).all()
    out = []
    for item in rows:
        f = item.audience_filter_json or {}
        recipients = f.get("recipients") or []
        audience_n = len(recipients) if isinstance(recipients, list) else int(f.get("recipient_count") or 0)
        sent = int(
            await session.scalar(
                select(func.count(NotificationDelivery.id)).where(
                    NotificationDelivery.delivery_key.like(f"%broadcast:{item.id}:%"),
                    NotificationDelivery.status == "sent",
                )
            )
            or 0
        )
        errors = int(
            await session.scalar(
                select(func.count(NotificationDelivery.id)).where(
                    NotificationDelivery.delivery_key.like(f"%broadcast:{item.id}:%"),
                    NotificationDelivery.status.in_(["failed", "blocked", "unreachable", "uncertain"]),
                )
            )
            or 0
        )
        out.append({
            "id": item.id,
            "title": item.title,
            "text": item.text,
            "audience_type": str(item.audience_type),
            "status": str(item.status),
            "audience_count": audience_n,
            "sent": sent,
            "errors": errors,
            "scheduled_at": item.scheduled_at.isoformat() if getattr(item, "scheduled_at", None) else None,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        })
    return out
