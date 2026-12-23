"""Terms, checkpoints, position tasks and handover for the 2027 leadership seats.

UserOffice stays the source of the actual appointment. This module never ends
an appointment on its own; it only stops 2027 access after the one-year term
and prepares the reviews the people lead and chair must carry out.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.goals_2027_models import LeadershipSeat
from app.database.models import Task, User, UserOffice
from app.database.recruitment_2027 import RecruitmentDelivery
from app.services.audit_service import audit
from app.services.goals_2027_plan import END, POSITIONS, YEREVAN
from app.utils.constants import TaskStatus

TERM_POSITIONS = {"projects", "external", "community", "press", "people", "secretary",
                  "projects_dep", "external_dep", "community_dep",
                  "dir_culture", "dir_leadership", "dir_interactive", "dir_social", "dir_international"}
OPEN = (TaskStatus.NEW, TaskStatus.IN_PROGRESS, TaskStatus.REVIEW, TaskStatus.OVERDUE)


def add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    for last in (31, 30, 29, 28):
        try:
            return date(year, month, min(day.day, last))
        except ValueError:
            continue
    raise ValueError(day)


def term_end(position: str, starts: date) -> date | None:
    """Positions 3–8 and department deputies serve one year from appointment. Chair and deputy terms stay."""
    if position not in TERM_POSITIONS:
        return None
    return add_months(starts, 12) - timedelta(days=1)


def within_term(position: str, starts: date | None, today: date) -> bool:
    end = term_end(position, starts) if starts else None
    return end is None or today <= end


def checkpoints(position: str, starts: date) -> list[tuple[date, str]]:
    end = term_end(position, starts)
    if end is None:
        return []
    return [
        (starts + timedelta(days=30), "Разбор адаптации через 30 дней"),
        (add_months(starts, 4), "Оценка результатов за 4 месяца"),
        (add_months(starts, 8), "Оценка результатов за 8 месяцев"),
        (end - timedelta(days=30), "Рекомендация о продлении: срок полномочий истекает через 30 дней"),
        (end, "Итоги срока полномочий"),
    ]


async def checkpoint_notes(session: AsyncSession, links: dict[str, int], day: date) -> list[str]:
    """Lines for the chair and people lead on the day a review is due."""
    if not links:
        return []
    rows = await session.execute(
        select(UserOffice.id, UserOffice.starts_at, User.first_name, User.last_name)
        .join(User, User.id == UserOffice.user_id).where(UserOffice.id.in_(list(links.values())))
    )
    by_id = {oid: (starts, f"{first} {last or ''}".strip()) for oid, starts, first, last in rows}
    notes = []
    for position, oid in links.items():
        if oid not in by_id or not by_id[oid][0]:
            continue
        starts, name = by_id[oid]
        for when, label in checkpoints(position, starts):
            if when == day:
                notes.append(f"{label} · {name} · {POSITIONS[position][0]}")
    return notes


async def create_position_tasks(session: AsyncSession, position: str, user_id: int, chair_id: int,
                                today: date) -> int:
    """Annual minimum tasks for the remaining period. No task is backdated or created already overdue."""
    if position not in POSITIONS or position == "chair" or today > END:
        return 0
    deadline = datetime.combine(END, time(21, 0), tzinfo=YEREVAN)
    existing = {
        (t.audience_filter_json or {}).get("goal")
        for t in await session.scalars(select(Task).where(Task.assignee_id == user_id, Task.status.in_(OPEN)))
        if (t.audience_filter_json or {}).get("position") == position
    }
    created = 0
    for index, goal in enumerate(POSITIONS[position][1]):
        if index in existing:
            continue
        session.add(Task(creator_id=chair_id, assignee_id=user_id, title=goal[:255],
                         description=f"Минимум первого полугодия 2027 по должности «{POSITIONS[position][0]}».",
                         deadline=deadline, status=TaskStatus.NEW, task_type="private", points=0,
                         audience_filter_json={"position": position, "goal": index}))
        created += 1
    return created


async def handover(session: AsyncSession, position: str, previous_user: int, successor: int | None,
                   chair_id: int) -> int:
    """Move open position tasks to the successor or the chair. History and personal records stay."""
    target = successor or chair_id
    moved = 0
    for task in await session.scalars(select(Task).where(Task.assignee_id == previous_user, Task.status.in_(OPEN))):
        if (task.audience_filter_json or {}).get("position") != position:
            continue
        task.assignee_id = target
        moved += 1
    return moved


async def seat(session: AsyncSession, position: str, previous_id: int | None, appointment_id: int | None,
               chair_id: int, today: date) -> dict[str, int]:
    """Point a 2027 seat at a real appointment: hand over tasks, create the minimum, greet the new holder.

    The caller has already checked the chair, the previous link and the appointment itself.
    """
    record = await session.get(LeadershipSeat, position, with_for_update=True)
    if record is None:
        record = LeadershipSeat(position=position)
        session.add(record)
    record.appointment_id = appointment_id
    record.chair_id = chair_id
    previous = previous_id and await session.get(UserOffice, previous_id)
    current = appointment_id and await session.get(UserOffice, appointment_id)
    successor = current.user_id if current else None
    moved = created = 0
    if previous and previous.user_id != successor:
        moved = await handover(session, position, previous.user_id, successor, chair_id)
    if current and (not previous or previous.user_id != successor):
        # While the seat was empty its open tasks waited with the chair; take them back, not duplicate them.
        moved += await handover(session, position, chair_id, successor, chair_id)
        created = await create_position_tasks(session, position, current.user_id, chair_id, today)
        holder = await session.get(User, current.user_id)
        if holder:
            await welcome(session, position, holder, current.id)
    await audit(session, actor_id=chair_id, action="goals_2027.position_link",
                entity_type="office_assignment", entity_id=appointment_id,
                old_value={"assignment": previous_id},
                new_value={"position": position, "assignment": appointment_id,
                           "handed_over": moved, "tasks_created": created})
    return {"handed_over": moved, "tasks_created": created}


async def welcome(session: AsyncSession, position: str, user: User, appointment_id: int) -> None:
    """One private card for the new leader, sent by the once-only outbox. Relinking does not repeat it."""
    key = f"r27:welcome:{position}:{appointment_id}"
    if not user.telegram_id or await session.scalar(
            select(RecruitmentDelivery.id).where(RecruitmentDelivery.delivery_key == key)):
        return
    goals = ("Задачи на полугодие:\n" + "\n".join("• " + g for g in POSITIONS[position][1])
             if POSITIONS[position][1] else "Задачи направления появятся в вашей «Панели»." if position.startswith("dir_")
             else "Участок работы и задачи согласуйте с руководителем департамента.")
    session.add(RecruitmentDelivery(
        campaign_id=None, delivery_key=key, chat_id=user.telegram_id,
        user_id=user.id, kind="welcome", status="queued",
        text=(f"{user.first_name}, вы назначены: {POSITIONS[position][0]}.\n\n{goals}\n\n"
              "Начать работу — Mini App, раздел «Я», кнопка «Панель». Отчёт по понедельникам в 10:00 по Еревану."),
    ))
