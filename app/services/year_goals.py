"""Common counters for the year, a goal for every department and leader, and the ERA coefficient.

A counter is a start value plus contributions. Any leader adds what was done; the author, the chair or the
deputy may take it back. The coefficient is calculated from records only, nobody can set it by hand.
"""
from __future__ import annotations

import calendar
import logging
import math
from datetime import date, datetime, timedelta

from aiogram import Bot
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.goals_2027_models import EraIndexDay, YearGoal, YearGoalEntry
from app.database.models import ProjectMember, Task, TaskSubmission, User
from app.services import leader_stats
from app.services.audit_service import audit
from app.services.goals_2027 import roster
from app.services.goals_2027_plan import ANNUAL, GOALS, START, YEAR_END, YEREVAN
from app.services.leader_space import HEADS, UNITS, holders, lead_of, my_units
from app.utils.constants import TaskStatus

logger = logging.getLogger(__name__)
YEAR = START.year
DAYS = (YEAR_END - START).days + 1
SEATS = ("projects_dep", "external_dep", "community_dep")
OWNERS = (*UNITS, *SEATS)
CHAT = "chat"
MAX = 1_000_000_000
BEHIND = 3  # months behind the plan that bring a goal to zero

# 266 → 500 is the chair's own figure and the meetings come from the approved 2027 plan. The other targets
# are twice the approved half-year minimum: a proposal, marked as such until the chair confirms it.
DEFAULTS = (
    ("chat", "chair", "Участники общего чата", "участников", 266, 500, CHAT, False),
    ("leaders_meetings", "deputy", "Встречи руководителей", "встреч", 0, ANNUAL["leaders_meetings"][1], None, False),
    ("council", "secretary", "Заседания Совета", "заседаний", 0, ANNUAL["council"][1], None, False),
    ("projects", "projects", "Реализованные проекты", "проектов", 0, 2 * GOALS["projects"][1], None, True),
    ("partners", "external", "Новые партнёры", "партнёров", 0, 2 * GOALS["partners"][1], None, True),
    ("new_members", "community", "Новые участники ЭРА", "участников", 0, 180, None, True),
    ("reach", "press", "Охват публикаций", "просмотров", 0, 2 * GOALS["reach"][1], None, True),
    ("reserve", "people", "Кадровый резерв", "человек", 0, 30, None, True),
)
PARTS = {  # title, weight, what it means
    "goals": ("Цели года", 40, "Насколько цели идут по плану года. Отставание на месяц снимает треть."),
    "timing": ("Задачи в срок", 25, "Доля задач руководителей, принятых до срока."),
    "active": ("Активные участники", 20, "Кто выполнил задачу или внёс вклад за 30 дней."),
    "reports": ("Отчёты недели", 15, "Доля недельных отчётов, которые сданы."),
}


class GoalError(ValueError):
    """The message is shown to the leader as is."""


class GoalDenied(PermissionError):
    pass


def manages(uid: int, people: dict[int, list[str]]) -> bool:
    return bool(HEADS & set(people.get(uid, [])))


def led_by(uid: int, people: dict[int, list[str]]) -> list[str]:
    """Owners this person answers for: units they lead and a deputy seat of their own."""
    seats = holders(people)
    return [key for key in UNITS if lead_of(key, seats) == uid] + [s for s in SEATS if s in people.get(uid, [])]


def area(owner: str) -> str:
    return "Вся команда" if owner == "chair" else UNITS[owner].title if owner in UNITS else \
        f"Заместитель, {UNITS[owner.removesuffix('_dep')].title}"


async def ensure(session: AsyncSession) -> None:
    """The starting set appears once. What the chair removes is archived and never comes back."""
    known = set(await session.scalars(select(YearGoal.slug).where(YearGoal.slug.is_not(None))))
    for name, owner, title, unit, start, target, source, draft in DEFAULTS:
        if (slug := f"{YEAR}:{name}") in known:
            continue
        try:
            async with session.begin_nested():
                session.add(YearGoal(year=YEAR, slug=slug, owner=owner, title=title, unit=unit, start=start,
                                     target=target, source=source, draft=draft))
        except IntegrityError:
            pass  # another leader opened the screen at the same moment


def elapsed(day: date) -> float:
    return min(max((day - START).days + 1, 0), DAYS) / DAYS


def pace(goal: YearGoal, value: int, day: date) -> dict:
    """Where the counter should be by now, and where it ends at the current speed."""
    whole, done, passed = goal.target - goal.start, value - goal.start, elapsed(day)
    lag = (whole * passed - done) / (whole / 12)
    score = round(100 * min(max(1 - lag / BEHIND, 0), 1))
    last = date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])
    month = max(math.ceil(goal.start + whole * elapsed(last)) - value, 0)
    # The first weeks say nothing about the whole year.
    forecast = max(round(goal.start + done / passed), 0) if (day - START).days >= 30 else None
    return {"score": score, "expected": round(goal.start + whole * passed), "month": month, "forecast": forecast,
            "state": "done" if value >= goal.target else "late" if lag > 1 else "ahead" if lag < -1 else "ok"}


async def totals(session: AsyncSession) -> dict[int, tuple[int, int]]:
    rows = await session.execute(
        select(YearGoalEntry.goal_id, func.sum(YearGoalEntry.amount), func.count(YearGoalEntry.user_id))
        .group_by(YearGoalEntry.goal_id))
    return {goal: (int(amount), count) for goal, amount, count in rows}


async def current(session: AsyncSession) -> list[YearGoal]:
    rows = await session.scalars(select(YearGoal).where(YearGoal.year == YEAR, YearGoal.archived.is_(False))
                                 .order_by(YearGoal.id))
    return sorted(rows, key=lambda g: (OWNERS.index(g.owner) if g.owner != "chair" else -1))


async def active_members(session: AsyncSession, now: datetime) -> int:
    """The same accepted work as in the half-year figures, but over 30 days: no drop on the first of a month."""
    since = now - timedelta(days=30)
    found = set(await session.scalars(select(TaskSubmission.user_id).where(
        TaskSubmission.status == "approved", TaskSubmission.reviewed_by.is_not(None),
        TaskSubmission.updated_at.between(since, now))))
    found |= set(await session.scalars(select(ProjectMember.user_id).where(
        ProjectMember.contribution_status == "confirmed", ProjectMember.contribution_confirmed_by.is_not(None),
        ProjectMember.contribution_confirmed_at.between(since, now))))
    found |= set(await session.scalars(select(Task.assignee_id).where(
        Task.assignee_id.is_not(None), Task.status == TaskStatus.COMPLETED, Task.updated_at.between(since, now))))
    return len(found)


async def index(session: AsyncSession, settings: Settings, people: dict[int, list[str]], now: datetime,
                goals: list[YearGoal], sums: dict[int, tuple[int, int]]) -> dict:
    day = now.astimezone(YEREVAN).date()
    measured = await leader_stats.measure(session, await leader_stats.since(session, settings, people), now,
                                          until=YEAR_END)
    add = {key: sum(row[key] for row in measured.values()) for key in ("due", "on_time", "reports", "weeks")}
    # A proposal is not a promise: only confirmed goals count.
    agreed = [pace(g, g.start + sums.get(g.id, (0, 0))[0], day)["score"] for g in goals if not g.draft]
    active, norm = await active_members(session, now), GOALS["active"][1]
    parts = {
        "goals": (round(sum(agreed) / len(agreed)) if agreed else None, f"целей в расчёте: {len(agreed)}"),
        "timing": (leader_stats.percent(add["on_time"], add["due"]), f"{add['on_time']} из {add['due']}"),
        "active": (min(round(100 * active / norm), 100), f"{active} из {norm}"),
        "reports": (leader_stats.percent(add["reports"], add["weeks"]), f"{add['reports']} из {add['weeks']}"),
    }
    weight = sum(PARTS[key][1] for key, (value, _) in parts.items() if value is not None)
    total = sum(PARTS[key][1] * value for key, (value, _) in parts.items() if value is not None)
    return {"value": round(total / weight) if weight else None,
            "parts": [{"key": key, "label": PARTS[key][0], "weight": PARTS[key][1], "value": value,
                       "fact": fact if value is not None else None, "about": PARTS[key][2]}
                      for key, (value, fact) in parts.items()]}


async def overview(session: AsyncSession, settings: Settings, uid: int, people: dict[int, list[str]],
                   now: datetime) -> dict:
    await ensure(session)
    day, seats = now.astimezone(YEREVAN).date(), holders(people)
    goals, sums = await current(session), await totals(session)
    names = await leader_stats.names(session, list(people))
    mine, own, boss = my_units(uid, people) | set(people.get(uid, [])), led_by(uid, people), manages(uid, people)
    score = await index(session, settings, people, now, goals, sums)
    before = await session.scalar(select(EraIndexDay).where(EraIndexDay.day <= day - timedelta(days=7))
                                  .order_by(EraIndexDay.day.desc()).limit(1))
    score["week"] = score["value"] - before.value if before and score["value"] is not None else None

    def card(goal: YearGoal) -> dict:
        added, count = sums.get(goal.id, (0, 0))
        value = goal.start + added
        lead = seats.get(goal.owner) if goal.owner in SEATS else lead_of(goal.owner, seats)
        return {"id": goal.id, "owner": goal.owner, "area": area(goal.owner), "lead": names.get(lead),
                "title": goal.title, "unit": goal.unit, "start": goal.start, "target": goal.target, "value": value,
                "count": count, "draft": goal.draft, "synced": goal.source == CHAT, "mine": goal.owner in mine,
                "can_edit": boss or goal.draft and goal.owner in own, **pace(goal, value, day)}

    taken = {g.owner for g in goals}
    missing = [o for o in OWNERS if o not in taken and (o in UNITS or o in seats)]
    return {"year": YEAR, "index": score, "goals": [card(g) for g in goals], "can_confirm": boss,
            "missing": [{"owner": o, "area": area(o), "mine": o in own} for o in missing if boss or o in own],
            "owners": [{"owner": o, "area": area(o)} for o in OWNERS if boss and (o in UNITS or o in seats)]}


async def find(session: AsyncSession, goal_id: int, *, lock: bool = False) -> YearGoal:
    query = select(YearGoal).where(YearGoal.id == goal_id, YearGoal.year == YEAR, YearGoal.archived.is_(False))
    goal = await session.scalar(query.with_for_update() if lock else query)
    if goal is None:
        raise GoalError("Эта цель уже закрыта. Обновите экран.")
    return goal


async def history(session: AsyncSession, goal_id: int, uid: int, people: dict[int, list[str]]) -> dict:
    goal = await find(session, goal_id)
    rows = (await session.execute(
        select(YearGoalEntry, User.first_name, User.last_name).outerjoin(User, User.id == YearGoalEntry.user_id)
        .where(YearGoalEntry.goal_id == goal_id).order_by(YearGoalEntry.day, YearGoalEntry.id))).all()
    value, points, by = goal.start, {START.isoformat(): goal.start}, {}
    for entry, first, last in rows:
        value += entry.amount
        points[max(entry.day, START).isoformat()] = value
        if entry.user_id:
            person = by.setdefault(entry.user_id, {"name": f"{first} {last or ''}".strip(), "amount": 0})
            person["amount"] += entry.amount
    boss = manages(uid, people)
    return {"points": [{"day": d, "value": v} for d, v in points.items()],
            "people": sorted(by.values(), key=lambda p: -p["amount"]),
            "entries": [{"id": e.id, "amount": e.amount, "note": e.note, "day": e.day,
                         "who": f"{first} {last or ''}".strip() if e.user_id else None,
                         "can_remove": bool(e.user_id) and (boss or e.user_id == uid)}
                        for e, first, last in reversed(rows[-50:])]}


async def add(session: AsyncSession, goal_id: int, actor: User, *, amount: int, note: str, token: str,
              now: datetime) -> None:
    """``token`` comes from the form: a repeated request after a lost answer adds nothing twice."""
    day = now.astimezone(YEREVAN).date()
    if not START <= day <= YEAR_END:
        raise GoalError("Счётчики работают в течение 2027 года.")
    goal = await find(session, goal_id, lock=True)
    key = f"{actor.id}:{token}"
    if await session.scalar(select(YearGoalEntry.id).where(YearGoalEntry.token == key)):
        return
    value = goal.start + (await totals(session)).get(goal_id, (0, 0))[0]
    if value + amount > MAX:
        raise GoalError("Слишком большое число. Проверьте, что вы ввели.")
    session.add(YearGoalEntry(goal_id=goal_id, user_id=actor.id, amount=amount, note=note, day=day, token=key))
    await audit(session, actor_id=actor.id, action="year_goals.added", entity_type="year_goal", entity_id=goal_id,
                new_value={"amount": amount, "note": note})


async def remove(session: AsyncSession, entry_id: int, actor: User, people: dict[int, list[str]]) -> None:
    entry = await session.get(YearGoalEntry, entry_id, with_for_update=True)
    if entry is None:
        return
    if entry.user_id is None or entry.user_id != actor.id and not manages(actor.id, people):
        raise GoalDenied("Убрать запись может её автор, Давид или Елена.")
    await session.delete(entry)
    await audit(session, actor_id=actor.id, action="year_goals.removed", entity_type="year_goal",
                entity_id=entry.goal_id, old_value={"amount": entry.amount, "note": entry.note})


async def save(session: AsyncSession, actor: User, people: dict[int, list[str]], *, goal_id: int | None,
               owner: str, title: str, unit: str, start: int, target: int) -> int:
    boss = manages(actor.id, people)
    goal = await find(session, goal_id, lock=True) if goal_id else None
    owner = goal.owner if goal else owner
    if owner not in OWNERS or not boss and (owner not in led_by(actor.id, people) or goal and not goal.draft):
        raise GoalDenied("Утверждённую цель меняют Давид или Елена.")
    if target <= start:
        raise GoalError("Цель должна быть больше того, что есть сейчас.")
    old = goal and {"title": goal.title, "start": goal.start, "target": goal.target}
    if goal is None:
        goal = YearGoal(year=YEAR, owner=owner)
        session.add(goal)
    goal.title, goal.unit, goal.start, goal.target = title, unit, start, target
    goal.draft = not boss  # a leader proposes, the chair or the deputy confirms
    await session.flush()
    await audit(session, actor_id=actor.id, action="year_goals.saved", entity_type="year_goal", entity_id=goal.id,
                old_value=old, new_value={"title": title, "start": start, "target": target})
    return goal.id


async def close(session: AsyncSession, goal_id: int, actor: User, people: dict[int, list[str]]) -> None:
    if not manages(actor.id, people):
        raise GoalDenied("Убрать цель могут Давид или Елена.")
    goal = await find(session, goal_id, lock=True)
    goal.archived = True
    await audit(session, actor_id=actor.id, action="year_goals.closed", entity_type="year_goal", entity_id=goal_id)


async def sync_chat(session: AsyncSession, bot: Bot, chat_id: int, now: datetime) -> int | None:
    """Bring the chat counter to the real number of people. People also leave, so the difference may be negative."""
    day = now.astimezone(YEREVAN).date()
    if not START <= day <= YEAR_END:
        return None
    actual = await bot.get_chat_member_count(chat_id)  # the same number Telegram shows in the chat
    goal = await session.scalar(select(YearGoal).where(
        YearGoal.year == YEAR, YearGoal.source == CHAT, YearGoal.archived.is_(False)).limit(1).with_for_update())
    if goal is None:
        return None
    key = f"sync:{goal.id}:{day.isoformat()}"
    entry = await session.scalar(select(YearGoalEntry).where(YearGoalEntry.token == key))
    gap = actual - goal.start - (await totals(session)).get(goal.id, (0, 0))[0]
    if gap and entry:
        entry.amount += gap
    elif gap:
        session.add(YearGoalEntry(goal_id=goal.id, amount=gap, note="Сверка с Telegram", day=day, token=key))
    return actual


async def run(bot: Bot, settings: Settings, session_factory) -> None:
    """Once an hour: real chat size, and today's coefficient for the weekly change. Sends no messages."""
    now = datetime.now(YEREVAN)
    if not START <= now.date() <= YEAR_END:
        return
    async with session_factory() as session:
        await ensure(session)
        await session.commit()
        if settings.general_chat_id:
            try:
                await sync_chat(session, bot, settings.general_chat_id, now)
                await session.commit()
            except Exception:  # Telegram may be unavailable: the counter simply waits for the next hour
                await session.rollback()
                logger.warning("Chat size was not read", exc_info=True)
        people = await roster(session, settings, now.date())
        score = await index(session, settings, people, now, await current(session), await totals(session))
        if score["value"] is None:
            return
        row = await session.get(EraIndexDay, now.date())
        if row is None:
            row = EraIndexDay(day=now.date())
            session.add(row)
        row.value, row.parts = score["value"], {p["key"]: p["value"] for p in score["parts"]}
        await session.commit()
