"""Private, opt-in H1 digests. Never uses a group chat as a fallback."""
from collections import defaultdict
from datetime import datetime, timedelta
from html import escape
import logging

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from sqlalchemy import select

from app.database.leadership_models import LeaderChatMembership
from app.database.models import LeadershipReport, Task, TaskDelivery, User
from app.database.system_models import NotificationDelivery
from app.services.feature_flags import Feature, feature_enabled
from app.services.appointments_2027 import checkpoint_notes
from app.services.projects_2027 import overdue_reviews
from app.services.goals_2027 import base_metrics, eligible, my_tasks, roster, seat_links, team_progress, utc
from app.services.goals_2027_calendar import agenda
from app.services.leader_space import UNIT
from app.services.goals_2027_plan import END, START, YEREVAN
from app.services.notification_service import safe_send_once
from app.utils.constants import TaskStatus
from app.utils.deep_links import miniapp_path_url


logger = logging.getLogger(__name__)
WINDOW = timedelta(hours=3)     # a restart or an outage in the morning must not lose the day
JUST = timedelta(minutes=10)


def open_slot(now, hour):
    """True from the chosen hour until the window closes. The ledger key keeps it one message a day."""
    start = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    return start <= now < start + WINDOW


def shortcut(settings, key):
    """Only private chats use WebAppInfo. The target screen rechecks access."""
    url = settings.effective_miniapp_url
    if not url or not url.startswith("https://"):
        return None
    is_task = key.startswith("24h:")
    path = "tasks/" + key.split(":")[1] if is_task else "goals-2027"
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="Открыть задание" if is_task else "Открыть цели и отчёт",
        web_app=WebAppInfo(url=miniapp_path_url(url, path)),
    )]])


async def summaries(session, notes, now):
    """One team snapshot, then only the recipient's own tasks. No scores."""
    if not any(notes.values()):
        return
    day = now.date()
    facts = await base_metrics(session, now, public=False)
    overview = (f"Прогресс команды — {team_progress(facts)}%\n"
                f"Впервые возглавили проект — {facts['leaders']} из 8")
    for uid, lines in notes.items():
        if not lines:
            continue
        lines.append(overview)
        personal = await my_tasks(session, uid, now)
        if day.weekday() in (0, 4):
            ready = sum(item["report_result"] for item in personal["completed"])
            label = "За последние 7 дней" if day.weekday() == 0 else "С начала недели"
            lines.append(f"{label} выполнено задач — {ready}")
        lines.append(f"На согласовании — {len(personal['review'])} · просрочено — {len(personal['late'])}")
        period = "month" if day.day == 1 else "week"
        upcoming = [item for item in personal[period] if item.get("reminders")
                    and day < item["reminders"]["due"].date() <= END
                    and not now - WINDOW < item["reminders"]["assignee"] <= now]
        if upcoming:
            lines.append("Ближайшие задачи")
            for item in upcoming[:4]:
                lines.append(f"{item['reminders']['due']:%d.%m в %H:%M} · {item['title']}")
            if len(upcoming) > 4:
                lines.append(f"Ещё задач — {len(upcoming) - 4}")


async def due(session, settings, now):
    day = now.date()
    people = await roster(session, settings, day)
    if not people:
        return []
    telegram = dict((await session.execute(
        select(User.id, User.telegram_id).where(User.id.in_(list(people)), *eligible())
    )).all())
    # The established weekly pulse already handles its own eligible recipients.
    pulse = set()
    if settings.leaders_chat_id:
        pulse = set(await session.scalars(select(LeaderChatMembership.user_id).where(
            LeaderChatMembership.leader_chat_id == settings.leaders_chat_id,
            LeaderChatMembership.is_weekly_pulse_eligible.is_(True),
        )))
    morning = open_slot(now, settings.goals_2027_digest_hour)
    followup = open_slot(now, settings.goals_2027_followup_hour)
    slot = settings.goals_2027_digest_hour if morning else settings.goals_2027_followup_hour
    notes = defaultdict(list)
    result = []
    if morning:
        for uid in people:
            notes[uid].extend(item for item in agenda(day)
                              if not (day.weekday() == 0 and uid in pulse and item == "Отчёт и задачи недели"))
        await summaries(session, notes, now)
        reviews = await checkpoint_notes(session, await seat_links(session, settings), day)
        stalled = await overdue_reviews(session, now)
        for uid, roles in people.items():
            if stalled and {"projects", "deputy"} & set(roles):
                notes[uid].extend(stalled[:10])
        for uid, roles in people.items():
            if reviews and {"chair", "people"} & set(roles):
                notes[uid].extend(reviews)
    if START <= day <= END and day.weekday() == 0 and followup:
        submitted = set(await session.scalars(select(LeadershipReport.owner_id).where(
            LeadershipReport.period_start == day, LeadershipReport.submitted_at.is_not(None),
        )))
        for uid in set(people) - submitted - pulse:
            notes[uid].append("Отчёт недели ещё не отправлен. Заполните его в разделе «Мой отчёт».")
    deputies = [uid for uid, roles in people.items() if "deputy" in roles]
    rows = await session.execute(
        select(Task.id, Task.assignee_id, Task.title, Task.deadline, Task.created_at).where(
            # Leadership tasks have their own daily reminder, see space_reminders.
            Task.assignee_id.in_(list(people)), Task.deadline.is_not(None), UNIT.is_(None),
            Task.deadline.between(utc(now) - timedelta(days=2), utc(now) + timedelta(days=1)),
            Task.status.in_([TaskStatus.NEW, TaskStatus.IN_PROGRESS, TaskStatus.OVERDUE]),
            ~select(TaskDelivery.id).where(
                TaskDelivery.task_id == Task.id, TaskDelivery.chat_key == "leaders"
            ).exists(),
        ).order_by(Task.deadline, Task.id)
    )
    for task_id, owner, title, deadline, created in rows:
        local = utc(deadline).astimezone(YEREVAN)
        if not START <= local.date() <= END:
            continue
        left = local - now
        # A late notice after an outage is better than none, but a task given less than a day before
        # its deadline was announced a moment ago.
        late = timedelta(hours=24) - WINDOW < left <= timedelta(hours=24) - JUST
        if timedelta(hours=24) - JUST < left <= timedelta(hours=24) or (
                late and local - utc(created) >= timedelta(hours=24)):
            key = f"24h:{task_id}:{owner}:{int(local.timestamp())}"
            result.append((owner, key, f"До срока {'меньше суток' if late else 'сутки'} · {title}\n"
                                       f"{local:%d.%m в %H:%M} по Еревану"))
        if morning and local.date() == day and local > now:
            notes[owner].append(f"Сегодня до {local:%H:%M} · {title}")
        if morning and local.date() == day - timedelta(days=1):
            for deputy in deputies:
                notes[deputy].append(f"Просрочено · {title} · №{task_id}")
    for uid, lines in notes.items():
        if lines:
            text = "ЭРА · " + day.strftime("%d.%m") + "\n\n" + "\n".join(dict.fromkeys(lines))
            if len(text) > 3400:
                text = text[:3350] + "…\nОстальные задачи — в панели руководства."
            result.append((uid, f"digest:{day}:{slot}:{uid}", text))
    return [(telegram[uid], key, text) for uid, key, text in result if uid in telegram
            and telegram[uid] > 0 and feature_enabled(settings, Feature.GOALS_2027, telegram[uid])]


async def send_due(bot, settings, session_factory, *, now: datetime | None = None):
    if (not bot or settings.dev_auth_enabled or not settings.goals_2027_reminders_enabled
            or settings.feature_goals_2027 == "OFF"):
        return
    local = (now or datetime.now(YEREVAN)).astimezone(YEREVAN)
    # The deputy can still receive June 30 overdue tasks on the following morning.
    if not START <= local.date() <= END + timedelta(days=1):
        return
    async with session_factory() as session:
        recipients = await due(session, settings, local)
        # The text changes during the window, so what was already tried is skipped here, before the ledger.
        tried = set(await session.scalars(select(NotificationDelivery.delivery_key).where(
            NotificationDelivery.delivery_key.in_(["goals-2027:" + key for _, key, _ in recipients]),
            ~((NotificationDelivery.status == "failed")
              & (NotificationDelivery.error_code == "telegram_retry_after")))))
    for telegram_id, key, text in recipients:
        if "goals-2027:" + key in tried:
            continue
        try:
            # The next run repeats only what Telegram confirmed it did not accept, with fresh text.
            await safe_send_once(
                bot, settings, telegram_id, escape(text), parse_mode="HTML", max_attempts=1,
                notification_type="leadership_h1", delivery_key="goals-2027:" + key,
                reply_markup=shortcut(settings, key), refresh_failed_payload=True,
            )
        except Exception:  # noqa: BLE001 - one broken message must not stop the others
            logger.exception("Leadership digest was not sent key=%s", key)
