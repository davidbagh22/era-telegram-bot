from __future__ import annotations

import asyncio
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import InputPollOption
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.content.era_public_pack import load_era_public_pack
from app.database.media_models import (
    MediaChannelDelivery,
    MediaChatNotice,
    MediaContentItem,
    MediaContentTask,
    MediaLibraryItem,
    MediaRequest,
)
from app.database.models import AppSetting, Direction, Event, Project, Task, User, UserDirection
from app.services.authorization_service import is_full_admin
from app.services.chat_registry_service import check_chats_health
from app.services.media_chat_activity_service import chat_activity_summary
from app.services.media_pipeline_service import is_calendar_managed
from app.utils.constants import ApplicationStatus, TaskStatus

MEDIA_SETTINGS_KEY = "media_os_settings"
# DELTA ToR §27-31: real Media ACL tiers, built on the existing
# Direction/UserDirection membership model (ToR §30 explicitly forbids a
# second roles table) rather than a binary "any approved participant" gate.
MEDIA_DIRECTION_NAME = "Медиа"
MediaAccessLevel = Literal["no_access", "pending", "member", "leader", "admin"]
MEDIA_TASK_POINTS = {
    "text": 50,
    "stories": 50,
    "design": 100,
    "photo": 100,
    "video": 150,
    "editing": 200,
}
MEDIA_TASK_KINDS = {
    "text": "Текст",
    "design": "Дизайн",
    "photo": "Фото",
    "video": "Видео",
    "editing": "Монтаж",
    "stories": "Сторис",
}
_MEDIA_TASK_TITLE_TEMPLATES = {
    "text": "Написать текст для «{rubric}»",
    "design": "Подготовить дизайн для «{rubric}»",
    "photo": "Сделать фото для «{rubric}»",
    "video": "Снять видео для «{rubric}»",
    "editing": "Смонтировать ролик для «{rubric}»",
    "stories": "Собрать сторис для «{rubric}»",
}
_FORMULAIC_MEDIA_TITLE = re.compile(
    r"^Медиа · (?P<kind>Текст|Дизайн|Фото|Видео|Монтаж|Stories|Сторис) · (?P<rubric>.+)$"
)
MEDIA_PACKAGES: dict[str, tuple[str, ...]] = {
    "announcement": ("text", "design"),
    "photo": ("photo",),
    "video": ("video",),
    "reels": ("video", "editing"),
    "full": ("text", "design", "photo", "video", "editing", "stories"),
}
WEEKDAY_OFFSET = {"ПН": 0, "СР": 2, "ПТ": 4, "ВС": 6}

DEFAULT_MEDIA_CONFIG: dict[str, Any] = {
    "auto_enabled": False,
    "paused_indefinitely": False,
    "paused_until": None,
}

LIBRARY_DEFAULTS = (
    (
        "chat",
        "Media Chat ЭРА",
        "Рабочий чат: задачи, координация и материалы.",
        "{media_chat_url}",
        10,
    ),
    (
        "channel",
        "Канал ЭРА",
        "Публичный канал, для которого работает контент-план.",
        "{era_channel_url}",
        20,
    ),
    (
        "template",
        "Canva — ЭРА",
        "Основной шаблон визуалов ЭРА.",
        "https://www.canva.com/design/DAGzsxPzP4E/5DAxg1OmRG6N3qQbr72pVA/edit?utm_content=DAGzsxPzP4E&utm_campaign=designshare&utm_medium=link2&utm_source=sharebutton",
        30,
    ),
    (
        "template",
        "Canva — КСООРС",
        "Шаблон для совместных публикаций КСООРС Армении.",
        "https://www.canva.com/design/DAG5K-l4SiI/dmKQtE-RMpDceNBq95_rqw/edit?utm_content=DAG5K-l4SiI&utm_campaign=designshare&utm_medium=link2&utm_source=sharebutton",
        40,
    ),
)


@dataclass(frozen=True)
class MediaAnalytics:
    planned: int
    # All-time count of tracked publications (ToR §67's channel_posts_total)
    # -- status=published only, never failed/skipped (ToR §37).
    published: int
    failed: int
    on_time_rate: float | None
    tasks_created: int
    tasks_completed: int
    # DELTA ToR §36-41: last-30-days slice of `published`, plus Media Chat
    # human-activity (§38-41's chat_messages_period/chat_active_authors_period).
    channel_posts_period: int
    chat_messages_period: int
    chat_active_authors_period: int


@dataclass(frozen=True)
class PublishResult:
    ok: bool
    code: str
    message_id: int | None = None


async def can_manage_media(
    session: AsyncSession, user: User | None, settings: Settings
) -> bool:
    if user is None:
        return False
    if settings.era_chair_user_id is not None:
        from app.services.media_leadership_service import is_media_chair
        if user.is_blocked or user.is_archived or user.application_status != ApplicationStatus.APPROVED:
            return False
        if is_media_chair(user, settings):
            return True
        return await session.scalar(select(Direction.id).where(
            Direction.name == MEDIA_DIRECTION_NAME, Direction.leader_id == user.id)) is not None
    if is_full_admin(user, settings, user.telegram_id):
        return True
    if user.is_blocked or user.is_archived:
        return False
    if user.telegram_id in settings.media_manager_ids:
        return True
    lead = await session.scalar(
        select(Direction.id).where(
            Direction.name == MEDIA_DIRECTION_NAME,
            Direction.leader_id == user.id,
        )
    )
    return lead is not None


async def _media_direction(session: AsyncSession) -> Direction | None:
    return await session.scalar(select(Direction).where(Direction.name == MEDIA_DIRECTION_NAME))


async def _media_membership_status(session: AsyncSession, user_id: int) -> str | None:
    return await session.scalar(
        select(UserDirection.status)
        .join(Direction, Direction.id == UserDirection.direction_id)
        .where(UserDirection.user_id == user_id, Direction.name == MEDIA_DIRECTION_NAME)
    )


async def media_access_level(
    session: AsyncSession, user: User | None, settings: Settings
) -> MediaAccessLevel:
    """DELTA ToR §28: NO_ACCESS / PENDING / MEDIA_MEMBER / MEDIA_LEADER / ADMIN.
    Checked in that priority so a Direction leader or admin always gets full
    access even if they never went through the member application flow."""
    if (
        user is None
        or user.is_blocked
        or user.is_archived
        or user.application_status != ApplicationStatus.APPROVED
    ):
        return "no_access"
    from app.services.media_leadership_service import is_media_chair
    if is_media_chair(user, settings) or (settings.era_chair_user_id is None and is_full_admin(user, settings, user.telegram_id)):
        return "admin"
    if await can_manage_media(session, user, settings):
        return "leader"
    status = await _media_membership_status(session, user.id)
    if status == "approved":
        return "member"
    if status == "pending":
        return "pending"
    return "no_access"


def can_use_media_hub(level: MediaAccessLevel) -> bool:
    return level not in ("no_access", "pending")


def media_permissions(level: MediaAccessLevel) -> dict[str, bool]:
    """ToR §67's Home/Media Hub `permissions` contract. MEDIA_MEMBER only
    ever gets tools_read; Content Plan, member management, analytics and
    publishing stay MEDIA_LEADER/ADMIN-only (ToR §29)."""
    if level in ("leader", "admin"):
        return {
            "tools_read": True,
            "content_plan_read": True,
            "content_plan_write": True,
            "members_manage": True,
            "analytics_read": True,
            "publications_manage": True,
        }
    if level == "member":
        return {
            "tools_read": True,
            "content_plan_read": False,
            "content_plan_write": False,
            "members_manage": False,
            "analytics_read": False,
            "publications_manage": False,
        }
    return {
        "tools_read": False,
        "content_plan_read": False,
        "content_plan_write": False,
        "members_manage": False,
        "analytics_read": False,
        "publications_manage": False,
    }


async def apply_for_media(session: AsyncSession, user: User) -> MediaAccessLevel:
    """Apply once per account, serializing concurrent taps on PostgreSQL.

    UserDirection is unique on user_id+direction_id; without a row lock two
    concurrent requests can both see no membership and one fails on flush.
    Locking the existing user (before reading the membership) also refreshes
    approval/block status, so a revoked applicant cannot race the API check.
    """
    locked_user = await session.scalar(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        locked_user is None
        or locked_user.is_blocked
        or locked_user.is_archived
        or locked_user.application_status != ApplicationStatus.APPROVED
    ):
        raise ValueError("media_apply_forbidden")
    direction = await _media_direction(session)
    if direction is None:
        raise ValueError("media_direction_missing")
    row = await session.scalar(
        select(UserDirection).where(
            UserDirection.user_id == user.id, UserDirection.direction_id == direction.id
        )
    )
    if row is None:
        session.add(UserDirection(user_id=user.id, direction_id=direction.id, status="pending"))
        await session.flush()
        return "pending"
    if row.status == "approved":
        return "member"
    row.status = "pending"
    await session.flush()
    return "pending"


async def decide_media_application(
    session: AsyncSession, target_user_id: int, action: Literal["approve", "reject", "revoke"],
    *, actor: User | None = None, settings: Settings | None = None
) -> None:
    """ToR §31 "Команда" approve/reject/revoke. Reject and revoke both land
    on status="rejected" -- the distinction that matters to the user (never
    applied vs. applied and declined) isn't meaningful to the ACL check,
    only to whoever is looking at the applications list."""
    await session.scalar(select(User.id).where(User.id == target_user_id).with_for_update())
    direction = await session.scalar(select(Direction).where(Direction.name == MEDIA_DIRECTION_NAME).with_for_update())
    if actor is not None and settings is not None:
        from app.services.media_scope_service import require_manager
        await require_manager(session, actor, settings)
    if direction is None:
        raise ValueError("media_direction_missing")
    row = await session.scalar(
        select(UserDirection).where(
            UserDirection.user_id == target_user_id, UserDirection.direction_id == direction.id
        )
    )
    if row is None:
        if action != "approve":
            raise ValueError("application_not_found")
        session.add(UserDirection(user_id=target_user_id, direction_id=direction.id, status="approved"))
    else:
        row.status = "approved" if action == "approve" else "rejected"
    if action != "approve":
        from app.services.media_scope_service import revoke_editor_grants
        await revoke_editor_grants(session, target_user_id, direction.id, actor_id=actor.id if actor else None)
    await session.flush()


async def list_media_applications(session: AsyncSession) -> list[tuple[User, datetime]]:
    direction = await _media_direction(session)
    if direction is None:
        return []
    rows = (
        await session.execute(
            select(User, UserDirection.created_at)
            .join(UserDirection, UserDirection.user_id == User.id)
            .where(UserDirection.direction_id == direction.id, UserDirection.status == "pending")
            .order_by(UserDirection.created_at.asc())
        )
    ).all()
    return [(row[0], row[1]) for row in rows]


async def list_media_members(session: AsyncSession) -> list[User]:
    direction = await _media_direction(session)
    if direction is None:
        return []
    return list(
        (
            await session.scalars(
                select(User)
                .join(UserDirection, UserDirection.user_id == User.id)
                .where(UserDirection.direction_id == direction.id, UserDirection.status == "approved")
                .order_by(User.first_name.asc())
            )
        ).all()
    )


async def media_config(session: AsyncSession) -> dict[str, Any]:
    row = await session.scalar(select(AppSetting).where(AppSetting.key == MEDIA_SETTINGS_KEY))
    stored = row.value if row and isinstance(row.value, dict) else {}
    return {**DEFAULT_MEDIA_CONFIG, **stored}


async def _save_media_config(session: AsyncSession, config: dict[str, Any]) -> dict[str, Any]:
    row = await session.scalar(select(AppSetting).where(AppSetting.key == MEDIA_SETTINGS_KEY))
    if row is None:
        row = AppSetting(key=MEDIA_SETTINGS_KEY, value=config)
        session.add(row)
    else:
        row.value = config
    await session.flush()
    return config


def _pause_active(config: dict[str, Any], now: datetime) -> bool:
    if config.get("paused_indefinitely"):
        return True
    raw = config.get("paused_until")
    if not raw:
        return False
    try:
        until = datetime.fromisoformat(str(raw))
    except ValueError:
        return False
    if until.tzinfo is None:
        until = until.replace(tzinfo=timezone.utc)
    return until > now


async def set_auto_enabled(
    session: AsyncSession,
    bot: Bot,
    settings: Settings,
    *,
    enabled: bool,
) -> dict[str, Any]:
    config = await media_config(session)
    if enabled:
        health = await check_chats_health(bot, settings)
        channel = next((item for item in health if item.chat_key == "era_channel"), None)
        if channel is None or not channel.ok:
            raise ValueError("channel_not_ready")
    config["auto_enabled"] = bool(enabled)
    await _save_media_config(session, config)
    return config


async def pause_publication(
    session: AsyncSession,
    *,
    until: datetime | None = None,
    indefinitely: bool = False,
) -> dict[str, Any]:
    config = await media_config(session)
    config["paused_indefinitely"] = bool(indefinitely)
    config["paused_until"] = until.astimezone(timezone.utc).isoformat() if until else None
    return await _save_media_config(session, config)


async def resume_publication(session: AsyncSession) -> dict[str, Any]:
    config = await media_config(session)
    config["paused_indefinitely"] = False
    config["paused_until"] = None
    return await _save_media_config(session, config)


def _scheduled_at(
    start_date: date,
    week: int,
    weekday: str,
    clock: str,
    timezone_name: str,
) -> datetime:
    hour, minute = (int(part) for part in clock.split(":", 1))
    local_date = start_date + timedelta(days=(week - 1) * 7 + WEEKDAY_OFFSET[weekday])
    local = datetime.combine(local_date, time(hour=hour, minute=minute), ZoneInfo(timezone_name))
    return local.astimezone(timezone.utc)


async def seed_media_os(session: AsyncSession, settings: Settings) -> None:
    """Seed the approved authored pack and permanent Media library idempotently."""
    pack = load_era_public_pack()
    start = date.fromisoformat(pack["start_date"])
    for item in pack["items"]:
        source_key = f"era-public:w{int(item['week']):02d}:{item['weekday']}"
        exists = await session.scalar(
            select(MediaContentItem.id).where(MediaContentItem.source_key == source_key)
        )
        if exists:
            continue
        session.add(
            MediaContentItem(
                source_kind="authored_pack",
                source_key=source_key,
                week=int(item["week"]),
                theme=item.get("theme"),
                rubric=item.get("rubric"),
                kind=item.get("kind") or "text",
                body=item.get("body"),
                poll_question=item.get("poll_question"),
                poll_options=list(item.get("poll_options") or []),
                scheduled_at=_scheduled_at(
                    start,
                    int(item["week"]),
                    item["weekday"],
                    item["default_time"],
                    settings.timezone,
                ),
                status="scheduled",
                metadata_json={"weekday": item["weekday"], "approved": True},
            )
        )

    format_values = {
        "media_chat_url": settings.media_chat_url,
        "era_channel_url": settings.era_channel_url,
    }
    manifest = await session.scalar(select(AppSetting).where(AppSetting.key == "media_library_seed_ids").with_for_update())
    if manifest is None:
        manifest = AppSetting(key="media_library_seed_ids", value={})
        session.add(manifest)
    seeded_ids = dict(manifest.value or {})
    for kind, title, description, url_template, sort_order in LIBRARY_DEFAULTS:
        if seeded_ids.get(title) and await session.get(MediaLibraryItem, seeded_ids[title]):
            continue
        exists = await session.scalar(select(MediaLibraryItem.id).where(MediaLibraryItem.title == title))
        if exists:
            seeded_ids[title] = exists
            continue
        item = MediaLibraryItem(kind=kind, title=title, description=description,
            url=url_template.format(**format_values), sort_order=sort_order, is_active=True)
        session.add(item)
        await session.flush()
        seeded_ids[title] = item.id
    manifest.value = seeded_ids
    await session.flush()


async def list_library(session: AsyncSession) -> list[MediaLibraryItem]:
    return list(
        (
            await session.scalars(
                select(MediaLibraryItem)
                .where(MediaLibraryItem.is_active.is_(True))
                .order_by(MediaLibraryItem.sort_order, MediaLibraryItem.id)
            )
        ).all()
    )


async def list_content(
    session: AsyncSession,
    *,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    status: str | None = None,
    limit: int = 250,
) -> list[MediaContentItem]:
    stmt = select(MediaContentItem)
    if date_from is not None:
        stmt = stmt.where(MediaContentItem.scheduled_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(MediaContentItem.scheduled_at < date_to)
    if status:
        stmt = stmt.where(MediaContentItem.status == status)
    stmt = stmt.order_by(MediaContentItem.scheduled_at, MediaContentItem.id).limit(limit)
    return list((await session.scalars(stmt)).all())


async def today_content(
    session: AsyncSession, settings: Settings, *, now: datetime | None = None
) -> list[MediaContentItem]:
    local_now = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(settings.timezone))
    local_start = datetime.combine(local_now.date(), time.min, ZoneInfo(settings.timezone))
    start = local_start.astimezone(timezone.utc)
    end = (local_start + timedelta(days=1)).astimezone(timezone.utc)
    return await list_content(session, date_from=start, date_to=end)


async def create_content(
    session: AsyncSession,
    *,
    creator_id: int,
    body: str | None,
    kind: Literal["text", "poll"] = "text",
    scheduled_at: datetime | None = None,
    title: str | None = None,
    rubric: str | None = None,
    poll_question: str | None = None,
    poll_options: list[str] | None = None,
    source_kind: str = "manual",
    source_type: str | None = None,
    source_id: int | None = None,
) -> MediaContentItem:
    now_key = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    item = MediaContentItem(
        source_kind=source_kind,
        source_key=f"{source_kind}:{creator_id}:{now_key}",
        source_type=source_type,
        source_id=source_id,
        title=title.strip() if title else None,
        rubric=rubric,
        kind=kind,
        body=body.strip() if body else None,
        poll_question=poll_question.strip() if poll_question else None,
        poll_options=[option.strip() for option in (poll_options or []) if option.strip()],
        scheduled_at=scheduled_at,
        status="scheduled" if scheduled_at else "draft",
        created_by=creator_id,
        metadata_json={},
    )
    session.add(item)
    await session.flush()
    return item


async def create_idea(session: AsyncSession, user: User, text: str) -> MediaContentItem:
    idea = await create_content(
        session,
        creator_id=user.id,
        body=text,
        source_kind="idea",
    )
    idea.status = "idea"
    return idea


async def reschedule_content(
    session: AsyncSession, item: MediaContentItem, scheduled_at: datetime
) -> MediaContentItem:
    if is_calendar_managed(item):
        raise ValueError("Используйте календарь выбранного направления")
    if item.status == "published":
        raise ValueError("already_published")
    item.scheduled_at = scheduled_at.astimezone(timezone.utc)
    item.status = "scheduled"
    await session.flush()
    return item


async def skip_content(session: AsyncSession, item: MediaContentItem) -> MediaContentItem:
    if is_calendar_managed(item):
        raise ValueError("Используйте календарь выбранного направления")
    if item.status == "published":
        raise ValueError("already_published")
    item.status = "skipped"
    await session.flush()
    return item


def _is_media_task(task: Task) -> bool:
    return bool((getattr(task, "reward_json", None) or {}).get("media_task"))


def media_task_display_title(task_kind: str, rubric: str | None) -> str:
    template = _MEDIA_TASK_TITLE_TEMPLATES.get(task_kind)
    if template is None:
        raise ValueError("invalid_media_task_kind")
    label = (rubric or "").strip() or "публикации ЭРА"
    return template.format(rubric=label)


MEDIA_TASK_TITLE_MAX_LENGTH = 255


def media_task_storage_title(task_kind: str, rubric: str | None) -> str:
    """Title persisted on Task.title, bounded to the column limit.

    Only the stored title is shortened; the full source title stays in
    reward_json["source_title"] and is shown in full by read-time presentation.
    """
    title = media_task_display_title(task_kind, rubric)
    if len(title) <= MEDIA_TASK_TITLE_MAX_LENGTH:
        return title
    template = _MEDIA_TASK_TITLE_TEMPLATES[task_kind]
    base_length = len(template.format(rubric=""))
    keep = MEDIA_TASK_TITLE_MAX_LENGTH - base_length - 1
    label = ((rubric or "").strip() or "публикации ЭРА")[:keep].rstrip()
    return template.format(rubric=f"{label}…")


def rewrite_formulaic_media_title(title: str) -> str | None:
    """Rewrite only unambiguous auto titles. Author titles stay untouched."""
    match = _FORMULAIC_MEDIA_TITLE.match((title or "").strip())
    if match is None:
        return None
    kind_label = match.group("kind")
    rubric = match.group("rubric").strip()
    kind_by_label = {label: key for key, label in MEDIA_TASK_KINDS.items()}
    kind_by_label["Stories"] = "stories"  # legacy formulaic English label
    task_kind = kind_by_label.get(kind_label)
    if task_kind is None:
        return None
    return media_task_display_title(task_kind, rubric)


async def rewrite_formulaic_media_task_titles(session: AsyncSession) -> int:
    """Correct stored formulaic media titles in place. No deletes."""
    tasks = list(
        (
            await session.scalars(
                select(Task).where(Task.title.like("Медиа · %"))
            )
        ).all()
    )
    changed = 0
    for task in tasks:
        if not _is_media_task(task):
            continue
        rewritten = rewrite_formulaic_media_title(task.title)
        if rewritten and rewritten != task.title:
            task.title = rewritten
            changed += 1
    if changed:
        await session.flush()
    return changed


async def _resolve_content_target_title(
    session: AsyncSession,
    item: MediaContentItem,
    *,
    explicit_title: str | None = None,
) -> str | None:
    if explicit_title and explicit_title.strip():
        return explicit_title.strip()
    if item.title and item.title.strip():
        return item.title.strip()
    if item.source_type == "event" and item.source_id:
        event = await session.get(Event, item.source_id)
        if event and event.title and event.title.strip():
            return event.title.strip()
    if item.source_type == "project" and item.source_id:
        project = await session.get(Project, item.source_id)
        if project and project.title and project.title.strip():
            return project.title.strip()
    return item.rubric


async def create_content_tasks(
    session: AsyncSession,
    item: MediaContentItem,
    *,
    creator_id: int,
    task_kinds: tuple[str, ...] | list[str],
    task_deadline: datetime | None = None,
    source_title: str | None = None,
) -> list[MediaContentTask]:
    links: list[MediaContentTask] = []
    if task_deadline is not None:
        # Explicit requester due date is the editorial task deadline as-is.
        deadline = task_deadline if task_deadline.tzinfo else task_deadline.replace(tzinfo=timezone.utc)
    else:
        deadline = item.scheduled_at or (datetime.now(timezone.utc) + timedelta(days=7))
        # Give the team a buffer before publication whenever the item is still in
        # the future, but never create a deadline in the past.
        deadline = max(datetime.now(timezone.utc) + timedelta(hours=4), deadline - timedelta(hours=24))
    target_title = await _resolve_content_target_title(
        session, item, explicit_title=source_title
    )
    for task_kind in task_kinds:
        if task_kind not in MEDIA_TASK_KINDS:
            raise ValueError("invalid_media_task_kind")
        existing = await session.scalar(
            select(MediaContentTask).where(
                MediaContentTask.content_id == item.id,
                MediaContentTask.task_kind == task_kind,
            )
        )
        if existing:
            links.append(existing)
            continue
        reward: dict[str, Any] = {
            "media_task": True,
            "media_content_id": item.id,
            "media_task_kind": task_kind,
            "counts_toward": ["media"],
        }
        if item.source_type and item.source_id:
            reward["source_type"] = item.source_type
            reward["source_id"] = item.source_id
        if target_title and target_title not in {"События ЭРА", "Проекты ЭРА"}:
            reward["source_title"] = target_title
        task = Task(
            title=media_task_storage_title(task_kind, target_title),
            description=(
                "Подготовь материал для редакции ЭРА. Результат отправляется "
                "через стандартную сдачу задачи и после проверки учитывается в Медиа."
            ),
            creator_id=creator_id,
            deadline=deadline,
            points=MEDIA_TASK_POINTS[task_kind],
            status=TaskStatus.PUBLISHED,
            task_type="challenge",
            audience_filter_json={},
            reward_json=reward,
            chat_url=None,
            max_participants=1,
        )
        session.add(task)
        await session.flush()
        link = MediaContentTask(content_id=item.id, task_id=task.id, task_kind=task_kind)
        session.add(link)
        await session.flush()
        links.append(link)
    return links


async def media_tasks_for_user(
    session: AsyncSession, user_id: int, *, mine: bool, now: datetime | None = None
) -> list[Task]:
    from app.database.models import TaskParticipant
    from app.services.task_service import is_task_expired

    current = now or datetime.now(timezone.utc)
    if mine:
        stmt = (
            select(Task)
            .join(MediaContentTask, MediaContentTask.task_id == Task.id)
            .join(TaskParticipant, TaskParticipant.task_id == Task.id)
            .where(
                Task.status.in_(
                    [
                        TaskStatus.PUBLISHED,
                        TaskStatus.IN_PROGRESS,
                        TaskStatus.REVIEW,
                        TaskStatus.OVERDUE,
                    ]
                ),
                TaskParticipant.user_id == user_id,
                TaskParticipant.status.in_(["pending", "accepted", "joined"]),
            )
            .order_by(Task.deadline, Task.id)
        )
        return list((await session.scalars(stmt)).unique().all())
    stmt = (
        select(Task)
        .join(MediaContentTask, MediaContentTask.task_id == Task.id)
        .where(Task.status == TaskStatus.PUBLISHED)
        .order_by(Task.deadline, Task.id)
    )
    tasks = list((await session.scalars(stmt)).unique().all())
    return [task for task in tasks if not is_task_expired(task, now=current)]


async def request_media_package(
    session: AsyncSession,
    *,
    source_type: Literal["event", "project"],
    source_id: int,
    package_type: str,
    requester: User,
    settings: Settings,
    due_at: datetime | None = None,
    bot: Bot | None = None,
) -> MediaRequest:
    if package_type not in MEDIA_PACKAGES:
        raise ValueError("invalid_package")
    existing = await session.scalar(
        select(MediaRequest).where(
            MediaRequest.source_type == source_type,
            MediaRequest.source_id == source_id,
            MediaRequest.package_type == package_type,
        )
    )
    if existing:
        return existing

    if source_type == "event":
        source = await session.get(Event, source_id)
        if source is None:
            raise ValueError("source_not_found")
        allowed = source.created_by == requester.id or await can_manage_media(session, requester, settings)
        source_title = source.title
        scheduled_at = None
        if source.event_date and source.event_time:
            local = datetime.combine(
                source.event_date, source.event_time, ZoneInfo(settings.timezone)
            )
            scheduled_at = local.astimezone(timezone.utc) - timedelta(days=3)
    else:
        source = await session.get(Project, source_id)
        if source is None:
            raise ValueError("source_not_found")
        allowed = source.author_id == requester.id or await can_manage_media(session, requester, settings)
        source_title = source.title
        scheduled_at = None
    if not allowed:
        raise PermissionError("forbidden")

    if due_at is not None:
        if due_at.tzinfo is None:
            due_at = due_at.replace(tzinfo=timezone.utc)
        scheduled_at = due_at.astimezone(timezone.utc)

    content = await create_content(
        session,
        creator_id=requester.id,
        body=f"Медиа-пакет для {source_type}: {source_title}",
        kind="text",
        scheduled_at=scheduled_at,
        title=source_title,
        rubric="Проекты ЭРА" if source_type == "project" else "События ЭРА",
        source_kind="request",
        source_type=source_type,
        source_id=source_id,
    )
    meta: dict[str, Any] = {"source_title": source_title}
    if due_at is not None:
        meta["due_at"] = due_at.astimezone(timezone.utc).isoformat()
    request = MediaRequest(
        source_type=source_type,
        source_id=source_id,
        package_type=package_type,
        requester_id=requester.id,
        content_id=content.id,
        status="open",
        metadata_json=meta,
    )
    session.add(request)
    await session.flush()
    await create_content_tasks(
        session,
        content,
        creator_id=requester.id,
        task_kinds=MEDIA_PACKAGES[package_type],
        task_deadline=due_at,
        source_title=source_title,
    )
    if bot is not None:
        await _notify_media_request_brief(
            session,
            bot=bot,
            settings=settings,
            requester=requester,
            source_type=source_type,
            source_title=source_title,
            package_type=package_type,
            due_at=due_at,
            content_id=content.id,
        )
    return request


MEDIA_BRIEF_BY_PACKAGE = {
    "photo": "Нужно фото: минимум 20 кадров (горизонталь + детали).",
    "reels": "Нужно видео: минимум 16 кадров горизонтально + желательно короткий инфопродукт.",
    "video": "Нужно видео: минимум 16 кадров горизонтально.",
    "announcement": "Нужен пост о событии: текст + дизайн.",
    "full": (
        "Нужно: фото минимум 20 кадров, видео минимум 16 кадров горизонтально, "
        "желательно инфопродукт + пост о событии."
    ),
}


async def _notify_media_request_brief(
    session: AsyncSession,
    *,
    bot: Bot,
    settings: Settings,
    requester: User,
    source_type: str,
    source_title: str,
    package_type: str,
    due_at: datetime | None,
    content_id: int,
) -> None:
    """Short human brief into the media tasks topic — not a tech dump."""
    if settings.media_chat_id is None:
        return
    who = f"{requester.first_name} {requester.last_name or ''}".strip() or f"id {requester.id}"
    kind = "Проект" if source_type == "project" else "Событие"
    due_line = ""
    if due_at is not None:
        local = due_at.astimezone(ZoneInfo(settings.timezone))
        due_line = f"\nСрок: {local.strftime('%d.%m %H:%M')}"
    brief = MEDIA_BRIEF_BY_PACKAGE.get(package_type, MEDIA_BRIEF_BY_PACKAGE["full"])
    text = (
        f"🎬 Медиа-запрос\n"
        f"{kind}: {source_title}\n"
        f"Пакет: {package_type}\n"
        f"Кто: {who}"
        f"{due_line}\n\n"
        f"{brief}"
    )
    await _send_media_chat_notice(
        session,
        bot,
        settings,
        notice_key=f"media-request:{content_id}:{package_type}",
        notice_kind="request_brief",
        ref_type="media_content",
        ref_id=content_id,
        text=text,
    )


def _channel_target(settings: Settings) -> int | str:
    raw = settings.era_channel_id
    if isinstance(raw, int):
        return raw
    text = str(raw or "").strip()
    if text.lstrip("-").isdigit():
        return int(text)
    if text:
        return text if text.startswith("@") else f"@{text}"
    if settings.era_channel_username:
        return f"@{settings.era_channel_username.lstrip('@')}"
    raise ValueError("channel_not_bound")


def _delivery_key(item: MediaContentItem) -> str:
    stamp = item.scheduled_at.isoformat() if item.scheduled_at else "unscheduled"
    return f"era-channel:{item.id}:{stamp}"


# A seeded authored pack, an old metadata flag or an enabled scheduler is not
# approval for a specific future public ERA message. Populated only by a future
# audited human workflow; empty by default to fail closed.
APPROVED_SCHEDULED_MEDIA_PUBLICATIONS: frozenset[tuple[str, str, str]] = frozenset()


def _media_approval_key(item: MediaContentItem, target: int | str) -> tuple[str, str, str]:
    payload = {
        "kind": item.kind,
        "body": item.body,
        "poll_question": item.poll_question,
        "poll_options": list(item.poll_options or []),
        "scheduled_at": item.scheduled_at.isoformat() if item.scheduled_at else None,
        "source_key": item.source_key,
    }
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return (str(item.id), str(target), digest)


def _has_explicit_media_approval(item: MediaContentItem, settings: Settings) -> bool:
    try:
        target = _channel_target(settings)
    except ValueError:
        return False
    return _media_approval_key(item, target) in APPROVED_SCHEDULED_MEDIA_PUBLICATIONS


async def _send_content(bot: Bot, target: int | str, item: MediaContentItem):
    if item.kind == "poll":
        options = [InputPollOption(text=option) for option in (item.poll_options or [])]
        if not item.poll_question or len(options) < 2:
            raise ValueError("invalid_poll")
        return await bot.send_poll(
            chat_id=target,
            question=item.poll_question,
            options=options,
            is_anonymous=True,
        )
    if not item.body:
        raise ValueError("empty_content")
    return await bot.send_message(chat_id=target, text=item.body)


async def publish_content(
    session: AsyncSession,
    bot: Bot,
    settings: Settings,
    item: MediaContentItem,
    *,
    manual: bool,
) -> PublishResult:
    """Publish exactly once unless a human explicitly retries a known-safe failure."""
    if item.status == "published":
        return PublishResult(False, "already_published", item.telegram_message_id)
    workspace = item.metadata_json or {}
    if workspace.get("media_area", "era") != "era" or workspace.get("platform", "telegram") != "telegram":
        return PublishResult(False, "external_publication_requires_authorized_integration")
    if is_calendar_managed(item) and (not manual or item.status != "ready"):
        return PublishResult(False, "editorial_approval_required")
    if not manual and item.source_kind != "authored_pack":
        return PublishResult(False, "auto_authored_only")
    approved_target: int | str | None = None
    if not manual:
        try:
            approved_target = _channel_target(settings)
        except ValueError:
            return PublishResult(False, "channel_not_bound")
        if _media_approval_key(item, approved_target) not in APPROVED_SCHEDULED_MEDIA_PUBLICATIONS:
            return PublishResult(False, "approval_required")

    key = _delivery_key(item)
    delivery = await session.scalar(
        select(MediaChannelDelivery).where(MediaChannelDelivery.delivery_key == key)
    )
    if delivery is not None:
        if delivery.status == "sent":
            return PublishResult(False, "already_published", delivery.telegram_message_id)
        if delivery.status in {"claimed", "uncertain"}:
            return PublishResult(False, "delivery_needs_review")
        if delivery.status == "failed_safe" and manual:
            delivery.status = "claimed"
            delivery.claimed_at = datetime.now(timezone.utc)
            delivery.last_error = None
            await session.commit()
        else:
            return PublishResult(False, "delivery_not_retryable")
    else:
        delivery = MediaChannelDelivery(
            content_id=item.id,
            delivery_key=key,
            status="claimed",
            attempt_count=0,
            claimed_at=datetime.now(timezone.utc),
        )
        session.add(delivery)
        # Durable claim before the Telegram side effect is the core duplicate
        # protection: a process crash can leave `claimed`, but never a second
        # blind AUTO send on restart.
        await session.commit()

    # Reuse the exact destination checked before claiming the delivery receipt.
    target = approved_target if approved_target is not None else _channel_target(settings)
    message = None
    for attempt in range(1, 4):
        delivery.attempt_count = attempt
        try:
            message = await _send_content(bot, target, item)
            break
        except TelegramRetryAfter as exc:
            if attempt >= 3:
                delivery.status = "failed_safe"
                delivery.last_error = "telegram_retry_after_exhausted"
                await session.commit()
                await _notify_publish_failed(session, bot, settings, item, reason="telegram_retry_after_exhausted")
                return PublishResult(False, "retry_exhausted")
            await asyncio.sleep(min(max(float(exc.retry_after), 0.0), 30.0))
        except (TelegramForbiddenError, TelegramBadRequest) as exc:
            delivery.status = "failed_safe"
            delivery.last_error = type(exc).__name__
            await session.commit()
            await _notify_publish_failed(session, bot, settings, item, reason=type(exc).__name__)
            return PublishResult(False, "telegram_rejected")
        except TelegramAPIError as exc:
            # API errors don't prove a successful send. Treat them as
            # uncertain rather than retrying into a possible duplicate.
            delivery.status = "uncertain"
            delivery.last_error = type(exc).__name__
            await session.commit()
            await _notify_publish_failed(session, bot, settings, item, reason=type(exc).__name__)
            return PublishResult(False, "delivery_uncertain")
        except Exception as exc:  # network/runtime ambiguity: never blind retry  # noqa: BLE001
            delivery.status = "uncertain"
            delivery.last_error = type(exc).__name__
            await session.commit()
            await _notify_publish_failed(session, bot, settings, item, reason=type(exc).__name__)
            return PublishResult(False, "delivery_uncertain")

    if message is None:
        delivery.status = "uncertain"
        delivery.last_error = "no_message_result"
        await session.commit()
        await _notify_publish_failed(session, bot, settings, item, reason="no_message_result")
        return PublishResult(False, "delivery_uncertain")

    now = datetime.now(timezone.utc)
    message_id = int(message.message_id)
    delivery.status = "sent"
    delivery.sent_at = now
    delivery.telegram_message_id = message_id
    delivery.last_error = None
    item.status = "published"
    item.published_at = now
    item.telegram_message_id = message_id
    await session.commit()
    await _send_media_chat_notice(
        session,
        bot,
        settings,
        notice_key=f"published:{item.id}",
        notice_kind="published",
        ref_type="content",
        ref_id=item.id,
        text=f"Опубликовано ✓\n\n{item.rubric or item.theme or 'Материал'}",
    )
    return PublishResult(True, "published", message_id)


async def _notify_publish_failed(
    session: AsyncSession, bot: Bot, settings: Settings, item: MediaContentItem, *, reason: str
) -> None:
    """ToR §42 "Ошибка публикации" -- goes to the leader/admin-facing Media
    chat, same idempotent-per-item pattern as every other chat notice here."""
    await _send_media_chat_notice(
        session,
        bot,
        settings,
        notice_key=f"publish-failed:{item.id}",
        notice_kind="publish_failed",
        ref_type="content",
        ref_id=item.id,
        text=(
            "Публикация не вышла\n\n"
            f"{item.rubric or item.theme or 'Материал'}\n"
            f"Причина: {reason}\n\n"
            "Откройте редакцию, чтобы посмотреть и исправить вручную."
        ),
    )


async def publish_due_channel_content(
    bot: Bot,
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    now = datetime.now(timezone.utc)
    async with session_factory() as session:
        config = await media_config(session)
        if not config.get("auto_enabled") or _pause_active(config, now):
            return
        due = list(
            (
                await session.scalars(
                    select(MediaContentItem)
                    .where(
                        MediaContentItem.source_kind == "authored_pack",
                        MediaContentItem.status == "scheduled",
                        MediaContentItem.scheduled_at.is_not(None),
                        MediaContentItem.scheduled_at <= now,
                    )
                    .order_by(MediaContentItem.scheduled_at, MediaContentItem.id)
                    .limit(10)
                )
            ).all()
        )
        for item in due:
            await publish_content(session, bot, settings, item, manual=False)


async def _send_media_chat_notice(
    session: AsyncSession,
    bot: Bot,
    settings: Settings,
    *,
    notice_key: str,
    notice_kind: str,
    ref_type: str,
    ref_id: int,
    text: str,
) -> bool:
    if settings.media_chat_id is None:
        return False
    exists = await session.scalar(
        select(MediaChatNotice.id).where(MediaChatNotice.notice_key == notice_key)
    )
    if exists:
        return False
    from app.services.media_topics_service import delivery_topic
    from app.services.notification_service import safe_send_once
    thread_id = await delivery_topic(session, settings.media_chat_id, "tasks")
    if thread_id is None:
        return False
    result = await safe_send_once(bot, settings, settings.media_chat_id, text,
        delivery_key=f"media-notice:{notice_key}", notification_type="media_notice",
        message_thread_id=thread_id, max_attempts=1)
    if not result.sent or not result.message_id:
        return False
    session.add(
        MediaChatNotice(
            notice_key=notice_key,
            notice_kind=notice_kind,
            ref_type=ref_type,
            ref_id=ref_id,
            telegram_message_id=result.message_id,
            sent_at=datetime.now(timezone.utc),
        )
    )
    await session.commit()
    return True


async def _send_media_deadline_notice(session, bot, settings, task, now: datetime) -> bool:
    """Send only the closest due stage; never burst 24h and 3h together.

    The existing MediaChatNotice/NotificationDelivery keys provide durable
    idempotency across scheduler restarts and repeated scans. A missed 24h
    window does not cause a stale 24h message alongside the urgent 3h one.
    """
    if task.deadline is None:
        return False
    deadline = task.deadline
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    remaining = deadline.astimezone(timezone.utc) - now.astimezone(timezone.utc)
    if not timedelta(0) < remaining <= timedelta(hours=24):
        return False
    # Default to the existing 24h behavior until the owner authorizes
    # an additional automated 3h reminder in the real media chat.
    stage = "3h" if (getattr(settings, "media_deadline_3h_enabled", False)
                     and remaining <= timedelta(hours=3)) else "24h"
    return await _send_media_chat_notice(
        session, bot, settings,
        notice_key=f"task-{stage}:{task.id}:{task.deadline.isoformat()}",
        notice_kind=f"deadline_{stage}",
        ref_type="task", ref_id=task.id,
        text=(
            f"До дедлайна медиа-задачи осталось не больше {3 if stage == '3h' else 24} часов\n\n"
            f"{task.title}\n"
            f"Нужен результат до {deadline.astimezone(ZoneInfo(settings.timezone)).strftime('%d.%m %H:%M')}."
        ),
    )


async def process_media_chat_automation(
    bot: Bot,
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Reason-based Media Chat automation: weekly plan + missing-work reminders."""
    if settings.media_chat_id is None:
        return
    now = datetime.now(timezone.utc)
    local = now.astimezone(ZoneInfo(settings.timezone))
    async with session_factory() as session:
        if local.weekday() == 0 and local.hour >= 9:
            week_start = datetime.combine(local.date(), time.min, ZoneInfo(settings.timezone))
            week_end = week_start + timedelta(days=7)
            items = await list_content(
                session,
                date_from=week_start.astimezone(timezone.utc),
                date_to=week_end.astimezone(timezone.utc),
            )
            if items:
                lines = ["Медиа ЭРА · план недели", ""]
                for item in items:
                    when = item.scheduled_at.astimezone(ZoneInfo(settings.timezone)) if item.scheduled_at else None
                    lines.append(
                        f"• {when.strftime('%a %H:%M') if when else 'без даты'} — {item.rubric or item.theme or 'Контент'}"
                    )
                iso = local.date().isocalendar()
                await _send_media_chat_notice(
                    session,
                    bot,
                    settings,
                    notice_key=f"weekly-plan:{iso.year}:{iso.week}",
                    notice_kind="weekly_plan",
                    ref_type="week",
                    ref_id=iso.week,
                    text="\n".join(lines),
                )

        deadline_to = now + timedelta(hours=24)
        rows = (
            await session.execute(
                select(Task, MediaContentTask)
                .join(MediaContentTask, MediaContentTask.task_id == Task.id)
                .where(
                    Task.status.in_([TaskStatus.PUBLISHED, TaskStatus.IN_PROGRESS]),
                    Task.deadline > now,
                    Task.deadline <= deadline_to,
                )
                .order_by(Task.deadline)
            )
        ).all()
        for task, _link in rows:
            await _send_media_deadline_notice(session, bot, settings, task, now)


async def analytics(session: AsyncSession, settings: Settings | None = None) -> MediaAnalytics:
    planned = int(
        await session.scalar(
            select(func.count()).select_from(MediaContentItem).where(
                MediaContentItem.status.in_(["scheduled", "published", "skipped"])
            )
        )
        or 0
    )
    published = int(
        await session.scalar(
            select(func.count()).select_from(MediaContentItem).where(
                MediaContentItem.status == "published"
            )
        )
        or 0
    )
    failed = int(
        await session.scalar(
            select(func.count()).select_from(MediaChannelDelivery).where(
                MediaChannelDelivery.status.in_(["failed_safe", "uncertain"])
            )
        )
        or 0
    )
    published_rows = list(
        (
            await session.scalars(
                select(MediaContentItem).where(MediaContentItem.status == "published")
            )
        ).all()
    )
    scheduled_published = [
        item for item in published_rows if item.scheduled_at is not None and item.published_at is not None
    ]
    on_time = sum(
        1
        for item in scheduled_published
        if item.published_at <= item.scheduled_at + timedelta(minutes=15)
    )
    on_time_rate = (
        round(on_time / len(scheduled_published) * 100.0, 1)
        if scheduled_published
        else None
    )
    tasks_created = int(
        await session.scalar(select(func.count()).select_from(MediaContentTask)) or 0
    )
    tasks_completed = int(
        await session.scalar(
            select(func.count())
            .select_from(MediaContentTask)
            .join(Task, Task.id == MediaContentTask.task_id)
            .where(Task.status == TaskStatus.COMPLETED)
        )
        or 0
    )
    period_start = datetime.now(timezone.utc) - timedelta(days=30)
    channel_posts_period = int(
        await session.scalar(
            select(func.count()).select_from(MediaContentItem).where(
                MediaContentItem.status == "published",
                MediaContentItem.published_at >= period_start,
                func.coalesce(MediaContentItem.metadata_json["media_area"].as_string(), "era") == "era",
                func.coalesce(MediaContentItem.metadata_json["platform"].as_string(), "telegram") == "telegram",
            )
        )
        or 0
    )
    chat_messages_period = 0
    chat_active_authors_period = 0
    if settings is not None and settings.media_chat_id is not None:
        chat_summary = await chat_activity_summary(session, settings.media_chat_id)
        chat_messages_period = chat_summary.messages_30d
        chat_active_authors_period = chat_summary.active_authors_30d
    return MediaAnalytics(
        planned=planned,
        published=published,
        failed=failed,
        on_time_rate=on_time_rate,
        tasks_created=tasks_created,
        tasks_completed=tasks_completed,
        channel_posts_period=channel_posts_period,
        chat_messages_period=chat_messages_period,
        chat_active_authors_period=chat_active_authors_period,
    )
