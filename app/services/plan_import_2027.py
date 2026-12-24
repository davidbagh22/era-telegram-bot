"""One-time load of the leaders' task plan from a spreadsheet: checked as a whole, written as a whole.

Every task keeps the plan name and the row number, so a repeated run adds only the rows that are missing.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time

from openpyxl import load_workbook
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Task, User
from app.services.goals_2027_plan import YEREVAN
from app.services.leader_space import UNITS, create_task, holders, mark, route

SHEET = "Задачи"
COLUMNS = ("№", "Кому", "Тип", "Задача", "Что сделать", "Предлагаю", "Баллы", "Человек")
UNIT_KEYS = {"Департамент проектной деятельности": "projects", "Департамент внешних связей": "external",
             "Департамент развития сообщества": "community"} | {item.title: key for key, item in UNITS.items()}
PLAN = Task.audience_filter_json["plan"].as_string()
LOCK = 2027_0601


class PlanError(ValueError):
    """Lists every wrong row at once."""


@dataclass(frozen=True)
class Row:
    number: int
    unit: str
    seat: str | None
    title: str
    text: str
    deadline: datetime
    points: int
    places: int | None


def seat_for(unit: str, kind: str) -> str | None:
    """«Общая» goes to the unit, «Личная — …» to one position in it."""
    if kind == "Общая":
        return None
    seat = {"Личная — руководитель": unit, "Личная — заместитель": f"{unit}_dep",
            "Личная — секретарь": "secretary"}.get(kind)
    if seat not in UNITS[unit].seats:
        raise ValueError(f"тип «{kind}» не подходит")
    return seat


def parse(values: dict) -> Row:
    unit = UNIT_KEYS.get(values["Кому"])
    if unit is None:
        raise ValueError(f"неизвестное направление «{values['Кому']}»")
    seat = seat_for(unit, values["Тип"])
    title, body, day = str(values["Задача"] or "").strip(), str(values["Что сделать"] or "").strip(), values["Предлагаю"]
    points, places = values["Баллы"], values["Человек"]
    if not 3 <= len(title) <= 255 or not body or len(body) > 2000:
        raise ValueError("проверьте название и описание")
    if not isinstance(day, date):
        raise ValueError("срок должен быть датой")
    if type(points) is not int or not 0 <= points <= 200 or type(places) is not int or not 1 <= places <= 50:
        raise ValueError("баллы от 0 до 200, людей от 1 до 50")
    if seat and (points or places != 1):
        raise ValueError("личная задача: без баллов и для одного человека")
    end = datetime.combine(day.date() if isinstance(day, datetime) else day, time(23, 59), YEREVAN)
    return Row(int(values["№"]), unit, seat, title, body, end, points, None if seat else places)


def read_plan(path: str, now: datetime) -> list[Row]:
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        lines = list(book[SHEET].iter_rows(values_only=True))
    finally:
        book.close()
    head = list(lines[0]) if lines else []
    if missing := [name for name in COLUMNS if name not in head]:
        raise PlanError(f"Нет колонок: {', '.join(missing)}")
    rows, errors = [], []
    for line in lines[1:]:
        values = dict(zip(head, line))
        if all(values[name] is None for name in COLUMNS):
            continue
        try:
            row = parse(values)
            if row.deadline <= now:
                raise ValueError("срок уже прошёл")
            if any(row.number == other.number for other in rows):
                raise ValueError("номер повторяется")
            rows.append(row)
        except (TypeError, ValueError) as exc:
            errors.append(f"№{values['№']}: {exc}")
    if errors:
        raise PlanError("\n".join(errors))
    if not rows:
        raise PlanError("В таблице нет задач.")
    return rows


async def load_plan(session: AsyncSession, actor: User, people: dict[int, list[str]], now: datetime,
                    plan: str, rows: list[Row]) -> tuple[list[Row], int]:
    """Add the missing rows. Returns them and how many tasks reached a person. The caller commits."""
    if "chair" not in people.get(actor.id, []):
        raise PlanError("План загружает председатель.")
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK})
    # Cancelled and finished tasks count too: a repeated run must not bring them back.
    done = {(task.audience_filter_json or {}).get("row") for task in await session.scalars(
        select(Task).where(PLAN == plan))}
    added = [row for row in rows if row.number not in done]
    if added and (same := (await session.scalars(select(Task.title).where(
            PLAN.is_(None), Task.audience_filter_json["unit"].as_string().is_not(None),
            Task.title.in_([row.title for row in added])))).all()):
        raise PlanError(f"Такие задачи уже поставлены вручную: {', '.join(sorted(set(same)))}")
    # Only the chair is known here, so nobody gets a message per task: route() below sends one per person.
    alone = {actor.id: people[actor.id]}
    for row in added:
        task = await create_task(session, actor, alone, now, unit=row.unit, title=row.title, description=row.text,
                                 deadline=row.deadline, seat=row.seat, points=row.points, places=row.places)
        mark(task, plan=plan, row=row.number)
    await session.flush()
    return added, await route(session, people, holders(people).get("chair")) if added else 0
