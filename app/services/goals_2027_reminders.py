"""Private, opt-in H1 digests. Never uses a group chat as a fallback."""
from collections import defaultdict
from datetime import datetime, timedelta
from html import escape

from sqlalchemy import select

from app.database.leadership_models import LeaderChatMembership
from app.database.models import LeadershipReport, Task, TaskDelivery, User
from app.services.feature_flags import Feature, feature_enabled
from app.services.goals_2027 import eligible, roster, utc
from app.services.goals_2027_calendar import agenda
from app.services.goals_2027_plan import END, START, YEREVAN
from app.services.notification_service import safe_send_once
from app.utils.constants import TaskStatus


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
    morning = now.hour == settings.goals_2027_digest_hour and now.minute < 15
    followup = now.hour == settings.goals_2027_followup_hour and now.minute < 15
    notes = defaultdict(list)
    result = []
    if morning:
        for uid in people:
            notes[uid].extend(item for item in agenda(day)
                              if not (day.weekday() == 0 and uid in pulse and item == "Отчёт и задачи недели"))
    if day.weekday() == 0 and followup:
        submitted = set(await session.scalars(select(LeadershipReport.owner_id).where(
            LeadershipReport.period_start == day, LeadershipReport.submitted_at.is_not(None),
        )))
        for uid in set(people) - submitted - pulse:
            notes[uid].append("Отчёт недели ещё не отправлен. Заполните его в разделе «Мой отчёт».")
    deputies = [uid for uid, roles in people.items() if "deputy" in roles]
    rows = await session.execute(
        select(Task.id, Task.assignee_id, Task.title, Task.deadline).where(
            Task.assignee_id.in_(list(people)), Task.deadline.is_not(None),
            Task.deadline.between(utc(now) - timedelta(days=2), utc(now) + timedelta(days=1)),
            Task.status.in_([TaskStatus.NEW, TaskStatus.IN_PROGRESS, TaskStatus.OVERDUE]),
            ~select(TaskDelivery.id).where(
                TaskDelivery.task_id == Task.id, TaskDelivery.chat_key == "leaders"
            ).exists(),
        ).order_by(Task.deadline, Task.id)
    )
    for task_id, owner, title, deadline in rows:
        local = utc(deadline).astimezone(YEREVAN)
        if not START <= local.date() <= END:
            continue
        if timedelta(hours=23, minutes=50) < local - now <= timedelta(hours=24):
            key = f"24h:{task_id}:{owner}:{int(local.timestamp())}"
            result.append((owner, key, f"До срока сутки · {title}\n{local:%d.%m в %H:%M} по Еревану"))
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
            result.append((uid, f"digest:{day}:{now.hour}:{uid}", text))
    return [(telegram[uid], key, text) for uid, key, text in result if uid in telegram
            and telegram[uid] > 0 and feature_enabled(settings, Feature.GOALS_2027, telegram[uid])]


async def send_due(bot, settings, session_factory, *, now: datetime | None = None):
    if (not bot or settings.dev_auth_enabled or not settings.goals_2027_reminders_enabled
            or settings.feature_goals_2027 == "OFF"):
        return
    local = (now or datetime.now(YEREVAN)).astimezone(YEREVAN)
    if not START <= local.date() <= END:
        return
    async with session_factory() as session:
        recipients = await due(session, settings, local)
    for telegram_id, key, text in recipients:
        await safe_send_once(
            bot, settings, telegram_id, escape(text), parse_mode="HTML", max_attempts=1,
            notification_type="leadership_h1", delivery_key="goals-2027:" + key,
        )
