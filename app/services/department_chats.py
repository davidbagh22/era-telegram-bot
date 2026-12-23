"""Verified department destinations. No fallback to the general chat or to another topic."""
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import re
from uuid import uuid4

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.goals_2027_models import DepartmentChat
from app.database.models import Department, Task, TaskDelivery, User
from app.services.audit_service import audit
from app.services.feature_flags import Feature, feature_enabled
from app.services.goals_2027 import roster, utc
from app.services.goals_2027_plan import YEREVAN
from app.services.notification_service import safe_send_once
from app.utils.constants import ApplicationStatus, TaskStatus
from app.utils.deep_links import task_submit_deep_link


class BindingError(ValueError):
    pass


PRIVATE_TEAMS = ("Проектная деятельность", "Развитие сообщества")


def team_name(label: str) -> str:
    base = re.sub(r"^(?:эра|era)\s*[|·—–-]\s*", "", label.strip(), flags=re.I)
    key = " ".join(base.casefold().split()).removeprefix("департамент ")
    return {"проектной деятельности": "проектная деятельность",
            "развития сообщества": "развитие сообщества"}.get(key, key)


def is_council(title: str) -> bool:
    return bool(re.search(r"\bсовет\b", title, flags=re.I))


def private_team(title: str) -> bool:
    return any(team_name(title) == team_name(name) for name in PRIVATE_TEAMS)


def telegram_target(value: str) -> int | str:
    value = value.strip().rstrip("/")
    if re.fullmatch(r"-[1-9][0-9]{3,15}", value):
        return int(value)
    match = re.fullmatch(r"(?:https://t\.me/|@)([A-Za-z][A-Za-z0-9_]{3,31})", value)
    if match:
        return "@" + match[1]
    raise BindingError("use_chat_command")


def authorized(actor: User, settings: Settings) -> bool:
    return bool(actor and actor.id == settings.era_chair_user_id and not actor.is_archived
                and not actor.is_blocked and actor.application_status == ApplicationStatus.APPROVED
                and feature_enabled(settings, Feature.GOALS_2027, actor.telegram_id))


async def verify(bot: Bot | None, target: str | int, settings: Settings, *, from_command=False) -> tuple[int, str]:
    if bot is None or settings.dev_auth_enabled:
        raise BindingError("bot_unavailable")
    try:
        chat = await bot.get_chat(target)
        if chat.type not in ("group", "supergroup") or chat.id >= 0:
            raise BindingError("group_required")
        if isinstance(target, int) and target != chat.id:
            raise BindingError("binding_changed")
        if chat.id in (settings.general_chat_id, settings.leaders_chat_id) or is_council(chat.title or ""):
            raise BindingError("org_chat_reserved")
        if private_team(chat.title or "") and (getattr(chat, "username", None) or getattr(chat, "active_usernames", None)):
            raise BindingError("private_group_required")
        if chat.is_forum and not from_command:
            raise BindingError("use_chat_command")
        member = await bot.get_chat_member(chat.id, bot.id)
        if member.status not in ("administrator", "member", "creator"):
            raise BindingError("bot_cannot_write")
        if (member.status == "member" and chat.permissions is not None
                and not chat.permissions.can_send_messages):
            raise BindingError("bot_cannot_write")
        return chat.id, (chat.title or "Группа ЭРА")[:255]
    except TelegramAPIError as exc:
        raise BindingError("chat_unavailable") from exc


async def bind(session: AsyncSession, actor: User, settings: Settings, department_id: int,
               chat_id: int, title: str, topic: int = 0) -> DepartmentChat:
    if (not authorized(actor, settings) or chat_id >= 0 or topic < 0
            or chat_id in (settings.general_chat_id, settings.leaders_chat_id)):
        raise BindingError("chair_required")
    if is_council(title):
        raise BindingError("org_chat_reserved")
    name = await session.scalar(select(Department.name).where(Department.id == department_id).with_for_update())
    if not name:
        raise BindingError("department_not_found")
    if private_team(name) or private_team(title):
        if team_name(name) != team_name(title):
            raise BindingError("team_mismatch")
        if chat_id in (settings.internal_department_chat_id, settings.external_department_chat_id, settings.media_chat_id):
            raise BindingError("org_chat_reserved")
    current = await session.get(DepartmentChat, department_id, with_for_update=True)
    if current is not None:
        if (current.chat_id, current.topic_id) == (chat_id, topic):
            return current
        raise BindingError("unbind_first")
    row = DepartmentChat(department_id=department_id, chat_id=chat_id, topic_id=topic, title=title,
                         enabled=False, revision=uuid4().hex, bound_by=actor.id)
    try:
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    except IntegrityError as exc:
        raise BindingError("already_bound") from exc
    await audit(session, actor_id=actor.id, action="department.chat_bound",
                entity_type="department", entity_id=department_id)
    return row


async def change(session: AsyncSession, actor: User, settings: Settings, department_id: int,
                 revision: str, action: str) -> None:
    if not authorized(actor, settings):
        raise BindingError("chair_required")
    row = await session.get(DepartmentChat, department_id, with_for_update=True, populate_existing=True)
    if not row or row.revision != revision:
        raise BindingError("binding_changed")
    if action == "unbind":
        await session.delete(row)
    elif action in ("enable", "pause"):
        if action == "enable" and (not settings.department_task_delivery_enabled or settings.dev_auth_enabled
                                   or settings.feature_goals_2027 != "ALL"):
            raise BindingError("delivery_disabled")
        row.enabled = action == "enable"
        row.revision = uuid4().hex
    else:
        raise BindingError("unknown_action")
    await audit(session, actor_id=actor.id, action="department.chat_" + action,
                entity_type="department", entity_id=department_id)


def announcement(task: Task) -> str:
    due = utc(task.deadline).astimezone(YEREVAN).strftime("%d.%m.%Y в %H:%M") if task.deadline else None
    text = f"Задание ЭРА · {task.title}\n\n{task.description}\n\nБаллы — {task.points}"
    return text + (f"\nСрок — {due} по Еревану" if due else "")


def eligible_task(task: Task, now: datetime) -> bool:
    return bool(task and task.task_type == "challenge" and task.status == TaskStatus.PUBLISHED
                and task.assignee_id is None and task.direction_id is None
                and (not task.deadline or utc(task.deadline) > now))


async def allowed_departments(session: AsyncSession, actor: User, settings: Settings) -> set[int]:
    from app.services.leaders_access_service import scopes

    if authorized(actor, settings):
        return set(await session.scalars(select(Department.id)))
    rights = await scopes(session, actor, settings)
    return {ident for kind, ident in rights if kind == "department" and ident}


async def available_routes(session: AsyncSession, actor: User, settings: Settings) -> list[dict]:
    if not settings.department_task_delivery_enabled or settings.dev_auth_enabled or settings.feature_goals_2027 != "ALL":
        return []
    allowed = await allowed_departments(session, actor, settings)
    rows = await session.execute(
        select(Department.name, DepartmentChat)
        .join(DepartmentChat, DepartmentChat.department_id == Department.id)
        .where(DepartmentChat.enabled.is_(True), DepartmentChat.bound_by == settings.era_chair_user_id,
               Department.id.in_(list(allowed))).order_by(Department.name)
    )
    return [{"id": row.department_id, "department": name, "chat": row.title,
             "topic": row.topic_id, "revision": row.revision} for name, row in rows]


async def preview(session: AsyncSession, settings: Settings) -> list[dict]:
    rows = await session.execute(
        select(Department.id, Department.name, DepartmentChat)
        .outerjoin(DepartmentChat, Department.id == DepartmentChat.department_id).order_by(Department.name)
    )
    return [{"id": did, "name": name, "chat": {
        "name": chat.title, "topic": chat.topic_id, "revision": chat.revision, "enabled": chat.enabled,
        "id": str(chat.chat_id),
    } if chat else None} for did, name, chat in rows]


def signature(row: DepartmentChat, task: Task) -> str:
    value = f"{row.revision}:{task.id}:{announcement(task)}"
    return sha256(value.encode()).hexdigest()


async def enqueue(session: AsyncSession, settings: Settings, task: Task, actor: User) -> None:
    """Enqueue in the task transaction. Only new, explicitly scoped open tasks qualify."""
    now = datetime.now(YEREVAN)
    if (not getattr(settings, "department_task_delivery_enabled", False) or settings.dev_auth_enabled
            or not task.department_id or not eligible_task(task, now)
            or not feature_enabled(settings, Feature.GOALS_2027, actor.telegram_id)):
        return
    # A group is not a tester audience. Require full rollout for group delivery.
    if settings.feature_goals_2027 != "ALL":
        return
    people = await roster(session, settings, now.date())
    if (actor.id not in people or task.creator_id != actor.id
            or task.department_id not in await allowed_departments(session, actor, settings)):
        return
    row = await session.get(DepartmentChat, task.department_id, with_for_update=True)
    if row and row.enabled and row.bound_by == settings.era_chair_user_id:
        session.add(TaskDelivery(
            task_id=task.id, chat_key=f"dept:{row.department_id}", chat_id=row.chat_id,
            message_thread_id=row.topic_id or None, status="queued",
            last_card_snapshot={"signature": signature(row, task)},
        ))
        await session.flush()


async def deliver_one(session: AsyncSession, bot: Bot, settings: Settings, receipt: TaskDelivery) -> None:
    """Lock, re-check the exact audience and payload, then use the existing durable ledger."""
    if not settings.department_task_delivery_enabled or settings.dev_auth_enabled or not bot:
        return
    if receipt.status != "queued" or not receipt.chat_key.startswith("dept:"):
        return
    task = await session.get(Task, receipt.task_id, with_for_update=True, populate_existing=True)
    now = datetime.now(YEREVAN)
    if not eligible_task(task, now) or not task.department_id:
        receipt.status = "cancelled"
        return
    row = await session.get(DepartmentChat, task.department_id, with_for_update=True, populate_existing=True)
    people = await roster(session, settings, now.date())
    author = await session.get(User, task.creator_id)
    if (settings.feature_goals_2027 != "ALL" or not row or not row.enabled or row.bound_by != settings.era_chair_user_id or not author
            or task.creator_id not in people or "chair" not in people.get(row.bound_by, ())
            or task.department_id not in await allowed_departments(session, author, settings)
            or not feature_enabled(settings, Feature.GOALS_2027, author.telegram_id)
            or row.chat_id in (settings.general_chat_id, settings.leaders_chat_id)
            or receipt.chat_key != f"dept:{row.department_id}" or row.chat_id != receipt.chat_id
            or (row.topic_id or None) != receipt.message_thread_id
            or (receipt.last_card_snapshot or {}).get("signature") != signature(row, task)):
        receipt.status = "cancelled"
        return
    # Telegram groups may have changed purpose since the original confirmation.
    try:
        _, live_title = await verify(bot, row.chat_id, settings, from_command=bool(row.topic_id))
    except BindingError as exc:
        receipt.status, receipt.error = "cancelled", str(exc)
        return
    if live_title != row.title or (private_team(live_title) and row.chat_id in settings.chat_ids):
        receipt.status, receipt.error = "cancelled", "binding_changed"
        return
    keyboard = None
    if settings.bot_username:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
            text="Открыть задание", url=task_submit_deep_link(settings.bot_username.lstrip("@"), task.id),
        )]])
    result = await safe_send_once(
        bot, settings, row.chat_id, escape(announcement(task)),
        delivery_key=f"department-task:{task.id}:{row.department_id}", notification_type="department_task",
        message_thread_id=row.topic_id or None, reply_markup=keyboard, parse_mode="HTML", max_attempts=1,
    )
    receipt.status = ("sent" if result.status == "sent" else
                      "uncertain" if result.status in ("pending", "sent_unconfirmed") else result.status)
    receipt.error = result.error_code
    receipt.telegram_message_id = result.message_id
    if receipt.status == "sent":
        receipt.sent_at = datetime.now(timezone.utc)


async def deliver_pending(bot: Bot, settings: Settings, session_factory) -> None:
    if not settings.department_task_delivery_enabled or settings.dev_auth_enabled or not bot:
        return
    async with session_factory() as session:
        for _ in range(20):
            async with session.begin():
                receipt = await session.scalar(
                    select(TaskDelivery).where(TaskDelivery.chat_key.like("dept:%"), TaskDelivery.status == "queued")
                    .order_by(TaskDelivery.id).limit(1).with_for_update(skip_locked=True)
                )
                if not receipt:
                    return
                await deliver_one(session, bot, settings, receipt)
