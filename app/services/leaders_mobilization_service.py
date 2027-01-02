"""Leaders chat mobilization, task reminders, working topics, and daily admin digest.

Covers:
- Section 1.3: Leaders task reminders (24h / 2h / unassigned author nudge /
  >24h review SLA / overdue marking + DM-to-card-reply fallback).
- Section 2: Leaders chat HQ pinned summary («Штаб»), fail-closed working
  topics for complex tasks/events with auto-close on completion/cancellation
  (overdue stays open), and Monday 09:00 Asia/Yerevan weekly summary in «Важно».
- Section 6: Concise daily admin action message («ЭРА · на сегодня», up to 2
  actions + 1 button, skipped when empty, restart-safe durable delivery key).
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone
from html import escape
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from sqlalchemy import func, or_, select, text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.leadership_models import WeeklyPulseCycle, WeeklyPulseParticipant
from app.database.models import (
    AppSetting,
    Event,
    LeadershipAttentionItem,
    Project,
    Task,
    TaskDelivery,
    TaskSubmission,
    User,
    UserQuestion,
)
from app.services.authorization_service import is_full_admin
from app.services.admin_analytics_service import management_report_recipients
from app.services.audit_service import audit
from app.services.leaders_topics_service import delivery_topic
from app.services.leaders_workcenter_service import sync_one_card
from app.services.leaders_workspace import (
    TERMINAL,
    _ensure_task_attention,
    check_responsible_access,
    compute_deadline_reminder,
    deadline_label,
    meta,
    set_meta,
)
from app.services.notification_service import safe_send_once
from app.utils.constants import ApplicationStatus, EventStatus, ProjectStatus, TaskStatus
from app.utils.deep_links import miniapp_path_url

logger = logging.getLogger(__name__)
YEREVAN = ZoneInfo("Asia/Yerevan")
ADMIN_TODAY_STATE_KEY = "admin-today-digest:last"
HQ_PIN_PREFIX = "leaders_hq_pin:"
WORKING_TOPIC_TASK_PREFIX = "leaders_working_topic:task:"
WORKING_TOPIC_EVENT_PREFIX = "leaders_working_topic:event:"


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


async def _advisory_lock(session: AsyncSession, key: str) -> None:
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        lock_id = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "big", signed=True)
        await session.execute(sql_text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_id})


async def _send_dm_or_card_reply(
    session: AsyncSession,
    bot: Bot,
    settings: Settings,
    *,
    recipient: User | None,
    delivery: TaskDelivery | None,
    delivery_key: str,
    dm_text: str,
    chat_reply_text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> bool:
    """Try DM first; if disabled/unreachable, reply to the task card in Leaders chat."""
    if recipient is not None and not recipient.is_blocked and not recipient.is_archived:
        dm_result = await safe_send_once(
            bot,
            settings,
            recipient.telegram_id,
            dm_text,
            delivery_key=f"{delivery_key}:dm",
            notification_type="leaders_task_reminder",
            reply_markup=reply_markup,
            parse_mode="HTML",
            max_attempts=1,
        )
        if dm_result.sent or dm_result.status in {"sent", "already_sent", "uncertain", "conflict"}:
            return dm_result.sent and not dm_result.duplicate
    if (
        delivery is None
        or not settings.leaders_chat_id
        or delivery.chat_id != settings.leaders_chat_id
        or not delivery.telegram_message_id
    ):
        return False
    try:
        thread_id = await delivery_topic(session, delivery.chat_id, "tasks")
    except ValueError:
        return False
    # Durable key ensures one notification per reason even on fallback.
    fallback = await safe_send_once(
        bot,
        settings,
        delivery.chat_id,
        chat_reply_text,
        delivery_key=f"{delivery_key}:chat",
        notification_type="leaders_task_reminder_fallback",
        message_thread_id=thread_id,
        reply_to_message_id=delivery.telegram_message_id,
        parse_mode="HTML",
        max_attempts=1,
    )
    return fallback.sent and not fallback.duplicate


async def run_leaders_task_reminders(
    bot: Bot,
    settings: Settings,
    session_factory,
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    """Process all Section 1.3 reminder rules and overdue transitions for Leaders tasks."""
    if not settings.leaders_chat_id:
        return {"deadline": 0, "unassigned": 0, "review_sla": 0, "overdue": 0}
    current = _utc(now or datetime.now(timezone.utc))
    assert current is not None
    stats = {"deadline": 0, "unassigned": 0, "review_sla": 0, "overdue": 0}

    async with session_factory() as session:
        rows = (
            await session.execute(
                select(Task, TaskDelivery)
                .join(TaskDelivery, TaskDelivery.task_id == Task.id)
                .where(
                    TaskDelivery.chat_key == "leaders",
                    TaskDelivery.chat_id == settings.leaders_chat_id,
                    Task.status.notin_(list(TERMINAL)),
                )
            )
        ).all()

        for task, delivery in rows:
            # 1. Ensure responsible still has access; if lost, raise admin attention.
            if not await check_responsible_access(session, settings, task):
                await session.flush()
                if bot is not None:
                    await sync_one_card(session, bot, settings, task)

            due = _utc(task.deadline)
            created_at = _utc(getattr(task, "created_at", None)) or current

            # 2. Review SLA (>24h pending review) -> one reminder to author/reviewer.
            if task.status == TaskStatus.REVIEW:
                submitted_raw = meta(task).get("submitted_at")
                submitted_at = None
                if isinstance(submitted_raw, str):
                    try:
                        submitted_at = _utc(datetime.fromisoformat(submitted_raw))
                    except ValueError:
                        submitted_at = None
                if submitted_at is None:
                    latest_sub = await session.scalar(
                        select(TaskSubmission)
                        .where(TaskSubmission.task_id == task.id, TaskSubmission.status == "pending")
                        .order_by(TaskSubmission.id.desc())
                    )
                    submitted_at = _utc(getattr(latest_sub, "created_at", None)) if latest_sub else None
                if submitted_at is not None and current >= submitted_at + timedelta(hours=24):
                    reviewer = await session.get(User, task.creator_id)
                    key = f"leaders-review-sla:{task.id}:{submitted_at.isoformat()}"
                    sent = await _send_dm_or_card_reply(
                        session,
                        bot,
                        settings,
                        recipient=reviewer,
                        delivery=delivery,
                        delivery_key=key,
                        dm_text=(
                            f"🔎 <b>Результат ждёт проверки более 24 часов</b>\n\n"
                            f"Задача #{task.id}: {escape(task.title)}\n"
                            f"Откройте карточку, чтобы принять или вернуть с комментарием."
                        ),
                        chat_reply_text=(
                            f"🔎 Результат по задаче #{task.id} («{escape(task.title)}») "
                            f"ждёт проверки более 24 часов."
                        ),
                    )
                    if sent:
                        stats["review_sla"] += 1
                continue

            # 3. Overdue detection -> mark OVERDUE, queue in admin attention, keep open.
            if due is not None and current >= due:
                if task.status != TaskStatus.OVERDUE:
                    task.status = TaskStatus.OVERDUE
                    await _ensure_task_attention(
                        session,
                        task,
                        owner_id=task.assignee_id or task.creator_id,
                        kind="overdue_tasks",
                        text=f"Просрочена задача #{task.id}: «{task.title}» (срок {deadline_label(due)}).",
                    )
                    stats["overdue"] += 1
                    await session.flush()
                    if bot is not None:
                        await sync_one_card(session, bot, settings, task)
                continue

            if due is None:
                continue

            remind_at, stage_kind = compute_deadline_reminder(due, created_at=created_at, now=created_at)
            if remind_at is None or current < remind_at:
                continue

            due_cycle = due.isoformat()
            # 4. No responsible yet (or nobody joined) -> remind author once (with grace for same-day tasks).
            if task.assignee_id is None:
                # For tasks issued for today (<24h), give team time to react before nudging author.
                same_day_grace = created_at + timedelta(minutes=min(60, max(15, int((due - created_at).total_seconds() // 120))))
                if (due - created_at) < timedelta(hours=24) and current < same_day_grace:
                    continue
                author = await session.get(User, task.creator_id)
                key = f"leaders-unassigned:{task.id}:{due_cycle}"
                admin_url = miniapp_path_url(settings.effective_miniapp_url, "admin", {"adminSection": "team-tasks"}) if settings.effective_miniapp_url else ""
                # The admin part is closed for heads without admin rights: they choose the person in the chat.
                by_admin = author is not None and is_full_admin(author, settings, author.telegram_id)
                markup = InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="Назначить ответственного", web_app=WebAppInfo(url=admin_url))
                    if by_admin else
                    InlineKeyboardButton(text="Назначить ответственного", callback_data=f"wc:reassign:{task.id}")
                ]]) if admin_url or not by_admin else None
                sent = await _send_dm_or_card_reply(
                    session,
                    bot,
                    settings,
                    recipient=author,
                    delivery=delivery,
                    delivery_key=key,
                    dm_text=(
                        f"⚠️ <b>У задачи нет ответственного</b>\n\n"
                        f"Задача #{task.id}: {escape(task.title)}\n"
                        f"Срок: {deadline_label(due)} (Ереван)\n"
                        f"Выберите ответственного среди лидеров."
                    ),
                    chat_reply_text=(
                        f"⚠️ Задача #{task.id} («{escape(task.title)}») приближается к сроку "
                        f"({deadline_label(due)}), но ответственный ещё не назначен."
                    ),
                    reply_markup=markup,
                )
                if sent:
                    stats["unassigned"] += 1
                continue

            # 5. Task in work with responsible -> remind responsible once for this deadline+assignee+stage.
            responsible = await session.get(User, task.assignee_id)
            key = f"leaders-deadline:{task.id}:{task.assignee_id}:{due_cycle}:{stage_kind}"
            label = "за сутки" if stage_kind == "24h" else "за 2 часа"
            resp_mention = (
                f"@{escape(responsible.username)}"
                if responsible and responsible.username
                else escape(f"{responsible.first_name} {responsible.last_name or ''}".strip()) if responsible else "Ответственный"
            )
            sent = await _send_dm_or_card_reply(
                session,
                bot,
                settings,
                recipient=responsible,
                delivery=delivery,
                delivery_key=key,
                dm_text=(
                    f"⏳ <b>Напоминание ({label})</b>\n\n"
                    f"Задача #{task.id}: {escape(task.title)}\n"
                    f"Срок: {deadline_label(due)} (Ереван)\n"
                    f"Когда команда будет готова — нажмите «Сдать результат»."
                ),
                chat_reply_text=(
                    f"⏳ {resp_mention}, напоминание ({label}) по задаче #{task.id}: "
                    f"«{escape(task.title)}». Срок: {deadline_label(due)}."
                ),
            )
            if sent:
                stats["deadline"] += 1
            # Owner decision 2026-12: the task's author (admin) gets the same
            # deadline heads-up, DM only, once per deadline stage.
            author = await session.get(User, task.creator_id) if task.creator_id != task.assignee_id else None
            if author is not None and not author.is_blocked and not author.is_archived:
                await safe_send_once(
                    bot,
                    settings,
                    author.telegram_id,
                    (
                        f"⏳ <b>Срок задачи {label}</b>\n\n"
                        f"Задача #{task.id}: {escape(task.title)}\n"
                        f"Ответственный: {resp_mention}\n"
                        f"Срок: {deadline_label(due)} (Ереван)"
                    ),
                    delivery_key=f"leaders-deadline-author:{task.id}:{due_cycle}:{stage_kind}",
                    notification_type="leaders_task_reminder",
                    parse_mode="HTML",
                    max_attempts=1,
                )

        await session.commit()
    return stats


# ---------------------------------------------------------------------------
# Section 2: Working topics (fail-closed durable claim + auto-close)
# ---------------------------------------------------------------------------


async def open_task_working_topic(
    session: AsyncSession,
    bot: Bot,
    settings: Settings,
    task: Task,
    *,
    actor_id: int,
    force: bool = False,
) -> dict:
    """Create a dedicated working topic in Leaders forum with fail-closed claim."""
    if not force and not getattr(settings, "feature_leaders_mobilization", False):
        raise ValueError("Рабочие темы чата лидеров выключены настройкой FEATURE_LEADERS_MOBILIZATION.")
    chat_id = settings.leaders_chat_id
    if not chat_id or chat_id == settings.general_chat_id:
        raise ValueError("Рабочий чат ЛИДЕРЫ не привязан.")
    if task.status in TERMINAL:
        raise ValueError("Нельзя открыть рабочую тему для закрытой задачи.")

    key = f"{WORKING_TOPIC_TASK_PREFIX}{chat_id}:{task.id}"
    await _advisory_lock(session, key)
    row = await session.scalar(select(AppSetting).where(AppSetting.key == key))
    if row is not None and isinstance(row.value, dict):
        thread_id = row.value.get("thread_id")
        if isinstance(thread_id, int) and thread_id > 0:
            return {"thread_id": thread_id, "reused": True, "closed": bool(row.value.get("closed"))}
        raise ValueError(
            "Предыдущее создание рабочей темы завершилось неоднозначно. "
            "Проверьте чат лидеров и привяжите существующую тему вручную."
        )

    chat = await bot.get_chat(chat_id)
    if not getattr(chat, "is_forum", False):
        raise ValueError("В чате лидеров не включён режим тем (форум).")

    # Commit durable 'creating' claim BEFORE Telegram API I/O.
    claim = AppSetting(
        key=key,
        value={"state": "creating", "task_id": task.id, "chat_id": chat_id, "created_by": actor_id},
        updated_by=actor_id,
    )
    session.add(claim)
    await session.commit()

    topic_name = f"Задача #{task.id}: {task.title}"[:120]
    try:
        topic = await bot.create_forum_topic(chat_id, name=topic_name)
        thread_id = getattr(topic, "message_thread_id", None)
        if type(thread_id) is not int or thread_id <= 0:
            raise ValueError("missing_thread_id")
    except Exception as exc:
        logger.exception("Working topic creation ambiguous for task=%s", task.id)
        raise ValueError("Не удалось подтвердить создание темы. Проверьте чат лидеров перед повтором.") from exc

    row = await session.scalar(select(AppSetting).where(AppSetting.key == key).with_for_update())
    row.value = {
        "state": "open",
        "thread_id": thread_id,
        "task_id": task.id,
        "chat_id": chat_id,
        "closed": False,
        "created_by": actor_id,
    }
    set_meta(task, working_topic_thread_id=thread_id, working_topic_closed=False)
    await audit(
        session, actor_id=actor_id, action="leaders.working_topic_opened",
        entity_type="task", entity_id=task.id, new_value={"thread_id": thread_id},
    )
    await session.commit()
    await sync_one_card(session, bot, settings, task)
    await session.commit()
    return {"thread_id": thread_id, "reused": False, "closed": False}


async def bind_existing_working_topic(
    session: AsyncSession,
    settings: Settings,
    task: Task,
    *,
    thread_id: int,
    actor_id: int,
) -> dict:
    """Reconcile an already-created Telegram topic after an ambiguous create response."""
    if type(thread_id) is not int or thread_id <= 1:
        raise ValueError("Некорректный ID темы.")
    chat_id = settings.leaders_chat_id
    if not chat_id:
        raise ValueError("Рабочий чат ЛИДЕРЫ не привязан.")
    key = f"{WORKING_TOPIC_TASK_PREFIX}{chat_id}:{task.id}"
    row = await session.scalar(select(AppSetting).where(AppSetting.key == key).with_for_update())
    payload = {
        "state": "open",
        "thread_id": thread_id,
        "task_id": task.id,
        "chat_id": chat_id,
        "closed": False,
        "bound_by": actor_id,
    }
    if row is None:
        session.add(AppSetting(key=key, value=payload, updated_by=actor_id))
    else:
        row.value = payload
        row.updated_by = actor_id
    set_meta(task, working_topic_thread_id=thread_id, working_topic_closed=False)
    await audit(
        session, actor_id=actor_id, action="leaders.working_topic_bound",
        entity_type="task", entity_id=task.id, new_value={"thread_id": thread_id},
    )
    return {"thread_id": thread_id, "bound": True}


async def close_task_working_topic(
    session: AsyncSession,
    bot: Bot,
    settings: Settings,
    task: Task,
    *,
    actor_id: int | None = None,
) -> bool:
    """Auto-close a task working topic ONLY on COMPLETED or CANCELLED (never OVERDUE)."""
    if task.status not in TERMINAL:
        return False
    chat_id = settings.leaders_chat_id
    thread_id = meta(task).get("working_topic_thread_id")
    if not chat_id or not isinstance(thread_id, int) or thread_id <= 1:
        return False
    if meta(task).get("working_topic_closed"):
        return True
    try:
        await bot.close_forum_topic(chat_id=chat_id, message_thread_id=thread_id)
    except TelegramBadRequest as exc:
        if not any(s in str(exc).lower() for s in ("already closed", "topic_closed", "topic_not_modified")):
            logger.warning("Failed to close task working topic task=%s thread=%s: %s", task.id, thread_id, exc)
            return False
    except Exception:
        logger.exception("Failed to close task working topic task=%s thread=%s", task.id, thread_id)
        return False

    key = f"{WORKING_TOPIC_TASK_PREFIX}{chat_id}:{task.id}"
    row = await session.scalar(select(AppSetting).where(AppSetting.key == key).with_for_update())
    if row is not None and isinstance(row.value, dict):
        row.value = {**row.value, "state": "closed", "closed": True, "closed_at": datetime.now(timezone.utc).isoformat()}
    set_meta(task, working_topic_closed=True)
    await audit(
        session, actor_id=actor_id, action="leaders.working_topic_closed",
        entity_type="task", entity_id=task.id, new_value={"thread_id": thread_id, "status": str(task.status)},
    )
    return True


async def close_completed_working_topics(bot: Bot, settings: Settings, session_factory) -> int:
    """Periodic sweep closing working topics for completed/cancelled tasks & events."""
    if not settings.leaders_chat_id or not getattr(settings, "feature_leaders_mobilization", False):
        return 0
    closed = 0
    async with session_factory() as session:
        rows = (
            await session.scalars(
                select(AppSetting).where(
                    AppSetting.key.like(f"{WORKING_TOPIC_TASK_PREFIX}{settings.leaders_chat_id}:%")
                )
            )
        ).all()
        for row in rows:
            if not isinstance(row.value, dict) or row.value.get("closed"):
                continue
            task_id = row.value.get("task_id")
            if not isinstance(task_id, int):
                continue
            task = await session.get(Task, task_id)
            if task is not None and task.status in TERMINAL:
                if await close_task_working_topic(session, bot, settings, task):
                    closed += 1
        event_rows = (
            await session.scalars(
                select(AppSetting).where(
                    AppSetting.key.like(f"{WORKING_TOPIC_EVENT_PREFIX}{settings.leaders_chat_id}:%")
                )
            )
        ).all()
        for row in event_rows:
            if not isinstance(row.value, dict) or row.value.get("closed"):
                continue
            event_id = row.value.get("event_id")
            thread_id = row.value.get("thread_id")
            if not isinstance(event_id, int) or not isinstance(thread_id, int):
                continue
            event = await session.get(Event, event_id)
            if event is not None and event.status in {EventStatus.COMPLETED, EventStatus.REPORT_SUBMITTED, EventStatus.CANCELLED}:
                try:
                    await bot.close_forum_topic(chat_id=settings.leaders_chat_id, message_thread_id=thread_id)
                    row.value = {**row.value, "state": "closed", "closed": True, "closed_at": datetime.now(timezone.utc).isoformat()}
                    closed += 1
                except TelegramBadRequest as exc:
                    if any(s in str(exc).lower() for s in ("already closed", "topic_closed", "topic_not_modified")):
                        row.value = {**row.value, "state": "closed", "closed": True}
                        closed += 1
                except Exception:
                    logger.exception("Failed to auto-close event working topic event=%s", event_id)
        if closed:
            await session.commit()
    return closed


# ---------------------------------------------------------------------------
# Section 2: Leaders HQ pinned message («Штаб») & Monday 09:00 summary
# ---------------------------------------------------------------------------


async def build_leaders_hq_snapshot(session: AsyncSession, settings: Settings, *, now: datetime | None = None) -> dict:
    current = _utc(now or datetime.now(timezone.utc))
    assert current is not None
    yerevan_today = current.astimezone(YEREVAN).date()
    week_end = yerevan_today + timedelta(days=7)

    overdue_tasks = int(
        await session.scalar(
            select(func.count(Task.id))
            .join(TaskDelivery, TaskDelivery.task_id == Task.id)
            .where(
                TaskDelivery.chat_key == "leaders",
                TaskDelivery.chat_id == settings.leaders_chat_id,
                Task.status.notin_(list(TERMINAL)),
                Task.deadline.is_not(None),
                Task.deadline < current,
            )
        )
        or 0
    )
    upcoming_events = list(
        (
            await session.scalars(
                select(Event)
                .where(
                    Event.status.in_([EventStatus.APPROVED, EventStatus.PUBLISHED, EventStatus.REGISTRATION_OPEN, EventStatus.ACTIVE]),
                    Event.event_date >= yerevan_today,
                    Event.event_date <= week_end,
                )
                .order_by(Event.event_date.asc(), Event.event_time.asc())
                .limit(5)
            )
        ).all()
    )
    open_decisions = int(
        await session.scalar(
            select(func.count(LeadershipAttentionItem.id)).where(
                LeadershipAttentionItem.status.in_(["open", "in_progress"])
            )
        )
        or 0
    )
    cycle = await session.scalar(select(WeeklyPulseCycle).order_by(WeeklyPulseCycle.id.desc()).limit(1))
    pulse_answered = 0
    pulse_total = 0
    if cycle is not None:
        pulse_total = int(
            await session.scalar(
                select(func.count(WeeklyPulseParticipant.id)).where(
                    WeeklyPulseParticipant.cycle_id == cycle.id,
                    WeeklyPulseParticipant.override.is_distinct_from("excluded"),
                )
            )
            or 0
        )
        pulse_answered = int(
            await session.scalar(
                select(func.count(WeeklyPulseParticipant.id)).where(
                    WeeklyPulseParticipant.cycle_id == cycle.id,
                    WeeklyPulseParticipant.status.in_(["submitted", "completed"]),
                )
            )
            or 0
        )
    return {
        "overdue_tasks": overdue_tasks,
        "upcoming_events": [{"id": e.id, "title": e.title, "date": e.event_date.isoformat()} for e in upcoming_events],
        "open_decisions": open_decisions,
        "pulse_answered": pulse_answered,
        "pulse_total": pulse_total,
    }


def render_leaders_hq_message(snapshot: dict, settings: Settings) -> tuple[str, InlineKeyboardMarkup | None]:
    events_count = len(snapshot["upcoming_events"])
    pulse_line = (
        f"Ответили {snapshot['pulse_answered']} из {snapshot['pulse_total']}"
        if snapshot["pulse_total"] > 0
        else "Нет активного цикла"
    )
    lines = [
        "🧭 <b>ШТАБ ЛИДЕРОВ ЭРА</b>",
        "",
        f"• Просрочено поручений: <b>{snapshot['overdue_tasks']}</b>",
        f"• События на неделе: <b>{events_count}</b>",
        f"• Вопросы на решение: <b>{snapshot['open_decisions']}</b>",
        f"• Пульс недели: <b>{pulse_line}</b>",
    ]
    if snapshot["upcoming_events"]:
        lines.append("")
        lines.append("Ближайшие мероприятия:")
        for ev in snapshot["upcoming_events"][:3]:
            lines.append(f"— {ev['date']}: {escape(ev['title'])}")
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(text="➕ Дать задачу", callback_data="wc:new"),
            InlineKeyboardButton(text="📋 Задачи", callback_data="wc:list:active"),
        ]
    ]
    if settings.effective_miniapp_url:
        rows.append([
            InlineKeyboardButton(
                text="Решить сейчас",
                web_app=WebAppInfo(url=miniapp_path_url(settings.effective_miniapp_url, "admin", {"adminSection": "decisions"})),
            ),
            InlineKeyboardButton(
                text="События",
                web_app=WebAppInfo(url=miniapp_path_url(settings.effective_miniapp_url, "admin", {"adminSection": "events"})),
            ),
        ])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


async def sync_leaders_hq_pin(bot: Bot, settings: Settings, session_factory, *, force: bool = False) -> dict:
    """Create or edit the single updatable «Штаб» pin in Leaders general topic."""
    if not force and not getattr(settings, "feature_leaders_mobilization", False):
        return {"status": "disabled"}
    chat_id = settings.leaders_chat_id
    if not chat_id or chat_id == settings.general_chat_id:
        return {"status": "not_configured"}
    async with session_factory() as session:
        snapshot = await build_leaders_hq_snapshot(session, settings)
        text, markup = render_leaders_hq_message(snapshot, settings)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        key = f"{HQ_PIN_PREFIX}{chat_id}"
        await _advisory_lock(session, key)
        row = await session.scalar(select(AppSetting).where(AppSetting.key == key).with_for_update())
        if row is not None and isinstance(row.value, dict):
            if row.value.get("digest") == digest and row.value.get("message_id"):
                return {"status": "unchanged", "message_id": row.value["message_id"]}
            if row.value.get("state") in {"sending", "uncertain"} and not row.value.get("message_id"):
                return {"status": "needs_review"}
            msg_id = row.value.get("message_id")
            if isinstance(msg_id, int) and msg_id > 0:
                try:
                    await bot.edit_message_text(
                        chat_id=chat_id, message_id=msg_id, text=text, reply_markup=markup, parse_mode="HTML"
                    )
                    row.value = {**row.value, "digest": digest, "updated_at": datetime.now(timezone.utc).isoformat()}
                    await session.commit()
                    return {"status": "updated", "message_id": msg_id}
                except TelegramBadRequest as exc:
                    if "message is not modified" in str(exc).lower():
                        row.value = {**row.value, "digest": digest}
                        await session.commit()
                        return {"status": "unchanged", "message_id": msg_id}
                    return {"status": "edit_failed", "error": str(exc)[:200]}
        # Durable claim before first publish
        if row is None:
            row = AppSetting(key=key, value={"state": "sending"})
            session.add(row)
        else:
            row.value = {"state": "sending"}
        await session.commit()
        try:
            sent = await bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")
            msg_id = getattr(sent, "message_id", None)
            if type(msg_id) is not int or msg_id <= 0:
                raise ValueError("missing_message_id")
            try:
                await bot.pin_chat_message(chat_id, msg_id, disable_notification=True)
            except TelegramAPIError:
                pass
        except Exception:
            row = await session.scalar(select(AppSetting).where(AppSetting.key == key).with_for_update())
            row.value = {"state": "uncertain"}
            await session.commit()
            raise
        row = await session.scalar(select(AppSetting).where(AppSetting.key == key).with_for_update())
        row.value = {"state": "sent", "message_id": msg_id, "digest": digest}
        await session.commit()
        return {"status": "created", "message_id": msg_id}


async def send_leaders_monday_summary(
    bot: Bot, settings: Settings, session_factory, *, now: datetime | None = None, force: bool = False
) -> bool:
    """Publish one Monday 09:00 Asia/Yerevan weekly summary in Leaders «Важно» topic."""
    if not force and not getattr(settings, "feature_leaders_mobilization", False):
        return False
    chat_id = settings.leaders_chat_id
    if not chat_id or chat_id == settings.general_chat_id:
        return False
    current = (now or datetime.now(timezone.utc)).astimezone(YEREVAN)
    if not force and (current.weekday() != 0 or (current.hour, current.minute) < (9, 0)):
        return False
    iso_year, iso_week, _ = current.isocalendar()
    async with session_factory() as session:
        try:
            thread_id = await delivery_topic(session, chat_id, "important")
        except ValueError:
            return False
        snapshot = await build_leaders_hq_snapshot(session, settings, now=current)
    lines = [
        f"📌 <b>Сводка недели ЭРА · {current:%d.%m.%Y}</b>",
        "",
        f"• Просроченных поручений: <b>{snapshot['overdue_tasks']}</b>",
        f"• Вопросов на решение команды: <b>{snapshot['open_decisions']}</b>",
    ]
    if snapshot["pulse_total"] > 0:
        lines.append(f"• Пульс: ответили <b>{snapshot['pulse_answered']} из {snapshot['pulse_total']}</b>")
    if snapshot["upcoming_events"]:
        lines.append("")
        lines.append("<b>Мероприятия этой недели:</b>")
        for ev in snapshot["upcoming_events"]:
            lines.append(f"— {ev['date']}: {escape(ev['title'])}")
    lines.append("")
    lines.append("Обсуждение ведём в общей или рабочей теме.")
    result = await safe_send_once(
        bot,
        settings,
        chat_id,
        "\n".join(lines),
        delivery_key=f"leaders-monday-summary:{chat_id}:{iso_year}-W{iso_week:02d}",
        notification_type="leaders_monday_summary",
        message_thread_id=thread_id,
        parse_mode="HTML",
        max_attempts=1,
    )
    return result.sent and not result.duplicate


# ---------------------------------------------------------------------------
# Section 6: Concise daily admin action message («ЭРА · на сегодня»)
# ---------------------------------------------------------------------------


async def collect_admin_today_actions(session: AsyncSession, *, now: datetime | None = None) -> list[dict]:
    """Collect only urgent admin actions for «ЭРА · на сегодня».

    Urgent: overdue tasks, requests that need a decision, and anything a person
    has been waiting on for too long. Fresh items are not urgent yet. ``keys``
    names the underlying rows, so a digest can tell new work from old.
    """
    current = _utc(now or datetime.now(timezone.utc))
    assert current is not None
    day_ago = current - timedelta(hours=24)
    actions: list[dict] = []

    # 1. Submitted results waiting for a check for more than a day
    review_tasks = (
        await session.scalars(
            select(Task)
            .where(Task.status == TaskStatus.REVIEW, Task.updated_at <= day_ago)
            .order_by(Task.updated_at.asc())
        )
    ).all()
    for t in review_tasks:
        actions.append({
            "kind": "task_review",
            "id": t.id,
            "keys": [f"task_review:{t.id}"],
            "label": f"Проверить результат: {t.title[:70]}",
            "admin_section": "tasks",
        })

    # 2. Leaders tasks missing responsible or blocked / leadership attention items
    open_items = (
        await session.scalars(
            select(LeadershipAttentionItem)
            .where(LeadershipAttentionItem.status.in_(["open", "in_progress"]))
            .order_by(LeadershipAttentionItem.created_at.asc())
        )
    ).all()
    for item in open_items:
        label = (item.resolution or "Разобрать запрос команды").strip().splitlines()[0][:80]
        actions.append({
            "kind": item.type,
            "id": item.id,
            "keys": [f"attention:{item.id}"],
            "label": label,
            "admin_section": "decisions",
        })

    # 3. Overdue tasks
    overdue = (
        await session.scalars(
            select(Task)
            .where(
                Task.status.in_([TaskStatus.NEW, TaskStatus.PUBLISHED, TaskStatus.IN_PROGRESS, TaskStatus.OVERDUE]),
                or_(Task.status == TaskStatus.OVERDUE, Task.deadline < current),
            )
            .order_by(Task.deadline.asc().nullslast())
        )
    ).all()
    for t in overdue:
        actions.append({
            "kind": "task_overdue",
            "id": t.id,
            "keys": [f"task_overdue:{t.id}"],
            "label": f"Просрочена задача: {t.title[:70]}",
            "admin_section": "decisions",
        })

    # 4. People and projects waiting too long
    waiting = (
        ("applications", "Рассмотреть заявки", "applications", select(User.id).where(
            User.application_status == ApplicationStatus.PENDING,
            User.is_archived.is_not(True), User.created_at <= day_ago)),
        ("questions", "Ответить на обращения", "decisions", select(UserQuestion.id).where(or_(
            UserQuestion.status.in_(["new", "open"]) & (UserQuestion.created_at <= day_ago),
            (UserQuestion.status == "thread_waiting") & (UserQuestion.waiting_since <= day_ago)))),
        ("projects", "Рассмотреть проекты", "decisions", select(Project.id).where(
            Project.status.in_([ProjectStatus.PENDING_REVIEW, ProjectStatus.INITIAL_REVIEW, ProjectStatus.VENUE_REVIEW]),
            Project.submitted_at <= current - timedelta(hours=72))),
    )
    for kind, label, section, query in waiting:
        ids = sorted((await session.scalars(query)).all())
        if ids:
            actions.append({
                "kind": kind,
                "id": 0,
                "keys": [f"{kind}:{ident}" for ident in ids],
                "label": f"{label} ({len(ids)})",
                "admin_section": section,
            })

    return actions


def render_admin_today_message(actions: list[dict], settings: Settings) -> tuple[str, InlineKeyboardMarkup] | None:
    """Format «ЭРА · на сегодня»: up to 2 concrete actions + 1 button. None if empty."""
    if not actions:
        return None
    top = actions[:2]
    remainder = len(actions) - len(top)
    lines = ["<b>ЭРА · на сегодня</b>"]
    for item in top:
        lines.append(escape(item["label"]))
    if remainder > 0:
        lines.append(f"И ещё {remainder} в очереди")

    if len(actions) == 1:
        section = actions[0]["admin_section"]
        params = {"adminSection": section}
    else:
        params = {"adminSection": "decisions"}

    if settings.effective_miniapp_url:
        url = miniapp_path_url(settings.effective_miniapp_url, "admin", params)
        markup = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Открыть дела", web_app=WebAppInfo(url=url))
        ]])
    else:
        markup = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Открыть дела", callback_data="admin:management:open")
        ]])
    return "\n".join(lines), markup


async def send_daily_admin_action_digest(
    bot: Bot,
    settings: Settings,
    session_factory,
    *,
    now: datetime | None = None,
    force: bool = False,
) -> int:
    """Send «ЭРА · на сегодня» only when something urgent has appeared.

    The same unresolved list is not repeated every morning: it comes back on
    Monday, next to the weekly report, or as soon as a new urgent item appears.
    """
    if not force and getattr(settings, "feature_management_reports", "OFF") == "OFF":
        return 0
    current = (now or datetime.now(timezone.utc)).astimezone(YEREVAN)
    if not force and (current.hour, current.minute) < (
        getattr(settings, "management_report_hour", 9),
        getattr(settings, "management_report_minute", 0),
    ):
        return 0
    async with session_factory() as session:
        actions = await collect_admin_today_actions(session, now=current)
        urgent = {key for item in actions for key in item["keys"]}
        state = await session.scalar(select(AppSetting).where(AppSetting.key == ADMIN_TODAY_STATE_KEY))
        fresh = urgent - set((state.value or {}).get("keys") or []) if state else urgent
        if not fresh and (not urgent or current.weekday() != 0):
            # Forget what was resolved, so the same item is new if it comes back.
            if state is not None:
                state.value = {**state.value, "keys": sorted(urgent)}
                await session.commit()
            return 0
        # New items first, so the two visible lines explain why the message came.
        actions.sort(key=lambda item: fresh.isdisjoint(item["keys"]))
        rendered = render_admin_today_message(actions, settings)
        if rendered is None:
            return 0
        recipients = await management_report_recipients(session, settings)
    text, markup = rendered
    day_key = current.date().isoformat()
    sent_count = 0
    for telegram_id in sorted(recipients):
        res = await safe_send_once(
            bot,
            settings,
            telegram_id,
            text,
            delivery_key=f"admin-today-digest:{day_key}:{telegram_id}",
            notification_type="admin_today_digest",
            reply_markup=markup,
            parse_mode="HTML",
            max_attempts=1,
        )
        if res.sent and not res.duplicate:
            sent_count += 1
    if sent_count:
        async with session_factory() as session:
            state = await session.scalar(select(AppSetting).where(AppSetting.key == ADMIN_TODAY_STATE_KEY))
            value = {"day": day_key, "keys": sorted(urgent)}
            if state is None:
                session.add(AppSetting(key=ADMIN_TODAY_STATE_KEY, value=value))
            else:
                state.value = value
            await session.commit()
    return sent_count
