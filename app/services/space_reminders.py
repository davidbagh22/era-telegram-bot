"""Daily reminders about leadership tasks until the work is handed in. One message a day for each person.

A week before the deadline, the day before, on the day, and every day after it. On Mondays everybody also sees
what is due in two weeks, or the nearest task when nothing is due so soon. A task marked «каждый день» is included from
the start. Whoever has to decide something is reminded too, and the author learns about overdue work once and
then on Mondays. Messages go through the once-only outbox, so a repeated run or a restart sends nothing twice.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import Task, User
from app.services.goals_2027 import roster, utc
from app.services.goals_2027_plan import YEREVAN
from app.services.leader_space import OPEN, UNIT, buttons, checker, holders, is_late, name_of, scope, tell, visible
from app.utils.constants import Role, TaskStatus

WINDOW = 3          # hours after the digest hour: a short outage does not lose the day
SHOWN = 8
WEEK, AHEAD = 7, 14  # days: one early reminder and the Monday look ahead
GROUPS = {"decide": "Ждут вашего ответа", "late": "Просрочено", "today": "Сегодня", "tomorrow": "Завтра",
          "daily": "В работе", "soon": "Впереди", "others": "Просрочено у других"}


def enabled(settings: Settings) -> bool:
    return (settings.goals_2027_reminders_enabled and settings.feature_goals_2027 != "OFF"
            and not settings.dev_auth_enabled)


def covers(settings: Settings) -> tuple:
    """Ordinary deadline reminders skip leadership tasks while this service is on."""
    return (UNIT.is_(None),) if enabled(settings) else ()


def before_today(iso: datetime | str | None, now: datetime) -> bool:
    value = datetime.fromisoformat(iso) if isinstance(iso, str) else iso
    return value is None or utc(value).astimezone(YEREVAN).date() < now.date()


def asked(task: Task, kind: str) -> str | None:
    return next((e["at"] for e in reversed(scope(task).get("log", [])) if e["kind"] == kind), None)


def days_late(task: Task, now: datetime) -> int:
    return max((now.date() - utc(task.deadline).astimezone(YEREVAN).date()).days, 0) if task.deadline else 0


def plan(tasks: list[Task], people: dict[int, list[str]], now: datetime) -> dict[int, dict[str, list[Task]]]:
    """Who hears about which task this morning. What appeared today was announced today already."""
    result: dict[int, dict[str, list[Task]]] = defaultdict(lambda: defaultdict(list))
    chair = holders(people).get("chair")
    later: dict[int, list[Task]] = defaultdict(list)
    for task in tasks:
        data = scope(task)
        if not before_today(task.created_at, now):
            continue
        boss = task.creator_id if task.creator_id in people else chair
        if data.get("move") and boss and before_today(asked(task, "ask_move"), now):
            result[boss]["decide"].append(task)
        if task.status == TaskStatus.REVIEW:
            judge = checker(task, people)
            if judge and before_today(asked(task, "done"), now):
                result[judge]["decide"].append(task)
            continue
        day = utc(task.deadline).astimezone(YEREVAN).date() if task.deadline else None
        late, overdue = is_late(task, now), days_late(task, now)
        doers = {task.assignee_id, *data.get("team", [])} - {None}
        if late and boss and boss not in doers and visible(task, boss, people) and (
                overdue == 1 or (overdue > 1 and now.weekday() == 0)):
            result[boss]["others"].append(task)
        if data.get("kind") == "request" and task.status == TaskStatus.NEW:
            for uid in doers:
                result[uid]["decide"].append(task)
            continue
        group = "late" if late else "today" if day == now.date() else (
            "tomorrow" if day == now.date() + timedelta(days=1) else "daily" if data.get("daily") else None)
        left = (day - now.date()).days if day else 0
        if group is None and (left == WEEK or (now.weekday() == 0 and 0 < left <= AHEAD)):
            group = "soon"
        for uid in doers:
            if group:
                result[uid][group].append(task)
            elif left > AHEAD:
                later[uid].append(task)
    if now.weekday() == 0:
        # A long task must not disappear for a month: on Mondays the nearest one is named anyway.
        for uid, waiting in later.items():
            if not result[uid]:
                result[uid]["soon"].append(min(waiting, key=lambda t: (utc(t.deadline), t.id)))
    return result


def line(task: Task, group: str, names: dict[int, str | None], now: datetime) -> str:
    due = utc(task.deadline).astimezone(YEREVAN) if task.deadline else None
    who = names.get(task.assignee_id) or "никто не назначен"
    if group == "decide":
        what = ("новый срок" if scope(task).get("move") else "результат" if task.status == TaskStatus.REVIEW else "просьба")
        return f"• {task.title} ({what}, {names.get(task.creator_id) if what == 'просьба' else who})"
    if group in ("late", "others"):
        return f"• {task.title} ({who + ', ' if group == 'others' else ''}срок был {due:%d.%m})" if due else f"• {task.title}"
    if group in ("today", "tomorrow"):
        return f"• {task.title}, до {due:%H:%M}"
    return f"• {task.title}" + (f", до {due:%d.%m}" if due else "")


def compose(groups: dict[str, list[Task]], names: dict[int, str | None], now: datetime) -> str:
    parts = [f"Напоминание · {now:%d.%m}"]
    for group, title in GROUPS.items():
        tasks = groups.get(group, [])
        if tasks:
            more = [f"И ещё {len(tasks) - SHOWN}"] if len(tasks) > SHOWN else []
            parts.append("\n".join([title, *(line(t, group, names, now) for t in tasks[:SHOWN]), *more]))
    if groups.get("late"):
        parts.append("Напомню завтра снова, пока задание не сдано. Если срок не подходит, попросите перенос.")
    return "\n\n".join(parts)[:3500]


def keyboard(user: User, tasks: list[Task]) -> dict:
    """One task is answered right here. Several tasks are opened by name."""
    if len(tasks) == 1:
        return buttons(user, tasks[0], None)
    path = "tasks" if user.role in (Role.PARTICIPANT, Role.ACTIVIST) else "space"
    return {"buttons": [[{"text": t.title[:48], "app": f"{path}/{t.id}"}] for t in tasks[:5]]}


async def queue(session: AsyncSession, settings: Settings, now: datetime) -> int:
    people = await roster(session, settings, now.date())
    if not people:
        return 0
    tasks = list(await session.scalars(select(Task).where(UNIT.is_not(None), Task.status.in_(OPEN))
                                       .order_by(Task.deadline, Task.id)))
    wanted = {t.assignee_id for t in tasks} | {t.creator_id for t in tasks}
    names = {u.id: name_of(u) for u in await session.scalars(select(User).where(User.id.in_(wanted - {None})))}
    messages = plan(tasks, people, now)
    for uid, groups in messages.items():
        user = await session.get(User, uid)
        if user is None:
            continue
        mentioned = list(dict.fromkeys(t for group in GROUPS for t in groups.get(group, [])))
        await tell(session, uid, f"daily:{now:%Y-%m-%d}", compose(groups, names, now),
                   payload=keyboard(user, mentioned))
    return len(messages)


async def run(settings: Settings, session_factory, *, now: datetime | None = None) -> int:
    now = (now or datetime.now(YEREVAN)).astimezone(YEREVAN)
    start = settings.goals_2027_digest_hour
    if not enabled(settings) or not start <= now.hour < start + WINDOW:
        return 0
    async with session_factory() as session:
        count = await queue(session, settings, now)
        await session.commit()
    return count
