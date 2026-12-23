"""Owner oversight of supervised administrators.

Some full admins (OWNER_SUPERVISED_ADMIN_TELEGRAM_IDS) act immediately, but
the owner gets a private notice about each of their audited actions and can
roll back a mistake. AuditLog is already the complete record of mutating
actions, so this only reads it after commit; nothing in the admin flows
changes. Off while the list is empty.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import AppSetting, AuditLog, Event, Task, User
from app.services.admin_activity_feed_service import ACTION_LABELS
from app.services.notification_service import safe_send_once

logger = logging.getLogger(__name__)

CURSOR_KEY = "owner_supervision:audit_cursor"
NOTICE_TYPE = "owner_supervised_admin_action"
BATCH_LIMIT = 50
# Sequence order is not commit order: a lower-id audit row may still be in
# flight. Rows younger than this are left for the next run so the cursor never
# jumps past an uncommitted action.
COMMIT_GRACE = timedelta(minutes=2)


async def _owner_chat(session: AsyncSession, settings: Settings, supervised: set[int]) -> int | None:
    explicit = settings.event_registration_owner_telegram_id
    owner: User | None = None
    if explicit:
        owner = await session.scalar(select(User).where(User.telegram_id == explicit))
    elif settings.era_chair_user_id:
        owner = await session.get(User, settings.era_chair_user_id)
    if owner is None or owner.is_blocked or owner.is_archived or not owner.telegram_id:
        return None
    if int(owner.telegram_id) in supervised:
        return None
    return int(owner.telegram_id)


# Analytics and other read-only traces share the audit ledger; they are not actions.
_SKIP_PREFIXES = ("product.",)
_SKIP_ENTITIES = {"product_event"}
_SKIP_WORDS = ("view", "opened", "seen", "read")

ENTITY_LABELS = {
    "user": "участник",
    "event": "мероприятие",
    "event_registration": "регистрация на мероприятие",
    "task": "задача",
    "task_submission": "сдача задачи",
    "project": "проект",
    "project_member": "участник проекта",
    "broadcast": "рассылка",
    "chat": "чат",
    "chat_join_request": "заявка в чат",
    "certificate": "сертификат",
    "department": "департамент",
    "department_application": "заявка в департамент",
    "direction": "направление",
    "office": "должность",
    "user_office": "должность",
    "office_assignment": "назначение",
    "position_application": "заявка на должность",
    "era_recruitment_application": "заявка в отборе",
    "faq": "вопрос-ответ",
    "app_setting": "настройки",
    "portfolio_item": "портфолио",
}

_VERBS = {
    "created": "создал(а)", "admin_created": "создал(а)", "updated": "изменил(а)", "edited": "изменил(а)",
    "deleted": "удалил(а)", "removed": "удалил(а)", "archived": "архивировал(а)", "approved": "одобрил(а)",
    "rejected": "отклонил(а)", "published": "опубликовал(а)", "cancelled": "отменил(а)", "canceled": "отменил(а)",
    "sent": "отправил(а)", "assigned": "назначил(а)", "completed": "завершил(а)", "confirmed": "подтвердил(а)",
    "issued": "выдал(а)", "blocked": "заблокировал(а)", "unblocked": "разблокировал(а)", "added": "добавил(а)",
}


def is_reportable(log: AuditLog) -> bool:
    action = (log.action or "").lower()
    if log.entity_type in _SKIP_ENTITIES or action.startswith(_SKIP_PREFIXES):
        return False
    return not any(word in action.rsplit(".", 1)[-1] for word in _SKIP_WORDS)


def describe_action(log: AuditLog, subject: str | None) -> str:
    """Plain Russian: what was done and to what, never internal codes."""
    if log.action in ACTION_LABELS:
        what = ACTION_LABELS[log.action]
        entity = ENTITY_LABELS.get(log.entity_type, "")
    else:
        verb = _VERBS.get((log.action or "").rsplit(".", 1)[-1].lower())
        entity = ENTITY_LABELS.get(log.entity_type, "")
        if verb and entity:
            what, entity = f"{verb} {entity}", ""
        else:
            what, entity = "внёс(ла) изменение в админке", entity
    if subject:
        return f"{what}: {subject}"
    return f"{what} ({entity})" if entity and entity not in what else what


async def _subjects(session: AsyncSession, logs: list[AuditLog]) -> dict[int, str]:
    """Human name of each action's object: person, event or task title."""
    models = {"user": User, "event": Event, "task": Task}
    found: dict[int, str] = {}
    for log in logs:
        model = models.get(log.entity_type)
        if model is None or log.entity_id is None:
            continue
        obj = await session.get(model, log.entity_id)
        if obj is None:
            continue
        if model is User:
            name = " ".join(p for p in (obj.first_name, obj.last_name) if p)
        else:
            name = f"«{obj.title}»" if obj.title else ""
        if name:
            found[log.id] = name
    return found


def format_digest(items: list[tuple[AuditLog, User, str | None]], timezone: str) -> str:
    tz = ZoneInfo(timezone)
    names = {(" ".join(p for p in (a.first_name, a.last_name) if p) or "Администратор") for _, a, _ in items}
    head = ", ".join(sorted(names))
    lines = []
    for log, actor, subject in items:
        when = log.created_at.astimezone(tz).strftime("%H:%M") if log.created_at else ""
        who = "" if len(names) == 1 else f"{actor.first_name or ''} "
        lines.append(f"• {when} {who}{describe_action(log, subject)}")
    return f"👁 {head} в админке\n\n" + "\n".join(lines)


async def deliver_supervised_admin_notices(bot: Bot, settings: Settings, session_factory) -> int:
    supervised = {int(value) for value in settings.owner_supervised_admin_telegram_ids or []}
    if not supervised:
        return 0
    async with session_factory() as session:
        cursor_row = await session.scalar(select(AppSetting).where(AppSetting.key == CURSOR_KEY))
        if cursor_row is None:
            # First run: start from now, never replay history.
            latest = await session.scalar(select(func.max(AuditLog.id))) or 0
            session.add(AppSetting(key=CURSOR_KEY, value={"last_id": int(latest)}))
            await session.commit()
            return 0
        last_id = int((cursor_row.value or {}).get("last_id", 0))
        owner_chat = await _owner_chat(session, settings, supervised)
        if owner_chat is None:
            logger.warning("Supervised admin notices skipped: owner account is not configured or inactive")
            return 0
        rows = (
            await session.execute(
                select(AuditLog, User)
                .join(User, User.id == AuditLog.actor_id)
                .where(AuditLog.id > last_id, AuditLog.created_at <= datetime.now().astimezone() - COMMIT_GRACE)
                .order_by(AuditLog.id)
                .limit(BATCH_LIMIT)
            )
        ).all()
        batch_end = last_id
        candidates: list[tuple[AuditLog, User]] = []
        for log, actor in rows:
            batch_end = log.id
            if actor.telegram_id is not None and int(actor.telegram_id) in supervised and is_reportable(log):
                candidates.append((log, actor))
        subjects = await _subjects(session, [log for log, _ in candidates])
        items = [(log, actor, subjects.get(log.id)) for log, actor in candidates]

    sent = 0
    advanced_to = batch_end
    if items:
        text = format_digest(items, settings.timezone)
        result = await safe_send_once(
            bot, settings, owner_chat, text,
            delivery_key=f"owner-supervision:digest:{items[0][0].id}-{items[-1][0].id}:{owner_chat}",
            notification_type=NOTICE_TYPE,
        )
        if result.status == "failed" and not result.duplicate:
            # Retryable failure: the same batch goes again next run.
            # Uncertain deliveries are never retried (the ledger keeps them).
            advanced_to = last_id
        sent = int(result.sent)

    if advanced_to != last_id:
        async with session_factory() as session:
            row = await session.scalar(select(AppSetting).where(AppSetting.key == CURSOR_KEY))
            if row is not None:
                row.value = {"last_id": int(advanced_to), "updated_at": datetime.now().astimezone().isoformat()}
                await session.commit()
    return sent
