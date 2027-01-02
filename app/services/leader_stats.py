"""Measured part of the leadership assessment and the head–deputy link.

Only three of the five criteria can be measured from records: deadlines, weekly reports and the
position minimums. Quality and team growth stay a reviewer's judgement. The figures are a hint for
the reviewer, never a stored score.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import LeadershipReport, Task, TaskSubmission, User, UserOffice
from app.services.goals_2027 import midnight, seat_links, utc
from app.services.goals_2027_plan import END, POSITIONS, START
from app.utils.constants import TaskStatus

HEADS = {"projects": "projects_dep", "external": "external_dep", "community": "community_dep"}
SKIP = (TaskStatus.DRAFT, TaskStatus.CANCELLED)


def percent(part: int, whole: int) -> int | None:
    return round(100 * part / whole) if whole else None


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


async def since(session: AsyncSession, settings, people: dict[int, list[str]]) -> dict[int, date]:
    """Each leader is measured from the later of 1 January and their appointment."""
    links = await seat_links(session, settings)
    starts = {}
    if links:
        for office in await session.scalars(select(UserOffice).where(UserOffice.id.in_(list(links.values())))):
            if office.starts_at:
                starts[office.user_id] = max(START, office.starts_at)
    return {uid: starts.get(uid, START) for uid in people}


async def measure(session: AsyncSession, starts: dict[int, date], now: datetime, *,
                  until: date = END) -> dict[int, dict]:
    """Per leader: tasks due so far and done on time, open overdue tasks, position minimums, reports."""
    result = {uid: {"due": 0, "on_time": 0, "overdue": 0, "goal_total": 0, "goal_done": 0,
                    "reports": 0, "weeks": 0} for uid in starts}
    if not starts:
        return {}
    first = midnight(min(starts.values()))
    # First-half figures by default: later deadlines never change the H1 assessment.
    last = min(now, midnight(until + timedelta(days=1)))
    # Acceptance time comes from the approved submission; a later edit of the task must not cost the credit.
    accepted = dict(((uid, tid), utc(at)) for uid, tid, at in await session.execute(
        select(TaskSubmission.user_id, TaskSubmission.task_id, func.min(TaskSubmission.updated_at))
        .where(TaskSubmission.user_id.in_(list(starts)), TaskSubmission.status == "approved",
               TaskSubmission.reviewed_by.is_not(None))
        .group_by(TaskSubmission.user_id, TaskSubmission.task_id)))
    rows = await session.execute(select(
        Task.id, Task.assignee_id, Task.status, Task.deadline, Task.updated_at, Task.audience_filter_json,
    ).where(Task.assignee_id.in_(list(starts)), Task.status.notin_(SKIP)))
    for task_id, uid, status, deadline, changed, scope in rows:
        item = result[uid]
        if (scope or {}).get("position") in POSITIONS:
            item["goal_total"] += 1
            item["goal_done"] += status == TaskStatus.COMPLETED
        if not deadline:
            continue
        due = utc(deadline)
        if due < max(first, midnight(starts[uid])) or due > last:
            continue
        item["due"] += 1
        done = accepted.get((uid, task_id)) or (utc(changed) if status == TaskStatus.COMPLETED and changed else None)
        if status == TaskStatus.COMPLETED and done and done <= due:
            item["on_time"] += 1
        elif status != TaskStatus.COMPLETED:
            item["overdue"] += 1
    this_week = monday(min(now.date(), until + timedelta(days=7)))
    sent = await session.execute(select(LeadershipReport.owner_id, LeadershipReport.period_start).where(
        LeadershipReport.owner_id.in_(list(starts)), LeadershipReport.submitted_at.is_not(None),
        LeadershipReport.period_start < this_week))
    weeks_sent: dict[int, set] = {}
    for uid, period in sent:
        if period >= monday(starts[uid]):
            weeks_sent.setdefault(uid, set()).add(period)
    for uid, start in starts.items():
        # Completed weeks only: the current one is still open for the report.
        result[uid]["weeks"] = max(0, (this_week - monday(start)).days // 7)
        result[uid]["reports"] = min(len(weeks_sent.get(uid, ())), result[uid]["weeks"])
    return result


def hints(item: dict) -> dict:
    """Suggested 0–100 points for the measurable criteria; None where there is nothing to measure yet."""
    timing = percent(item["on_time"], item["due"])
    return {"timing": timing, "reports": percent(item["reports"], item["weeks"]),
            "goals": percent(item["goal_done"], item["goal_total"])}


def row(uid: int, name: str, roles: list[str], item: dict, assessment: dict | None) -> dict:
    return {"id": uid, "name": name, "roles": roles, "hints": hints(item), "overdue": item["overdue"],
            "due": item["due"], "on_time": item["on_time"], "reports": item["reports"], "weeks": item["weeks"],
            "goal_done": item["goal_done"], "goal_total": item["goal_total"],
            "score": assessment and assessment["score"], "status": assessment and assessment["status"]}


def deputies_of(roles: list[str], people: dict[int, list[str]]) -> list[tuple[int, str]]:
    """Users appointed as deputies in the departments the actor heads."""
    wanted = {HEADS[r]: r for r in roles if r in HEADS}
    return [(uid, key) for uid, keys in people.items() for key in keys if key in wanted]


def head_of(deputy_key: str) -> str | None:
    return next((head for head, dep in HEADS.items() if dep == deputy_key), None)


async def names(session: AsyncSession, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    rows = await session.execute(select(User.id, User.first_name, User.last_name).where(User.id.in_(ids)))
    return {uid: f"{first} {last or ''}".strip() for uid, first, last in rows}
