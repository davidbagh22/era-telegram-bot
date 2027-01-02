"""One-time load of the leaders' task plan from a spreadsheet: checked as a whole, written as a whole.

Every task keeps the plan name and the row number, so a repeated run adds only the rows that are missing.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from hashlib import sha256
from typing import BinaryIO

from openpyxl import load_workbook
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Task, User
from app.services.goals_2027_plan import POSITIONS, YEREVAN
from app.services.leader_space import UNITS, create_task, holders, lead_of, mark, name_of, route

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


def read_plan(path: str | BinaryIO, now: datetime) -> list[Row]:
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


async def missing(session: AsyncSession, plan: str, rows: list[Row]) -> list[Row]:
    """Rows that are not loaded yet. Cancelled and finished tasks count too: a repeat must not bring them back."""
    done = {(task.audience_filter_json or {}).get("row") for task in await session.scalars(
        select(Task).where(PLAN == plan))}
    added = [row for row in rows if row.number not in done]
    if added and (same := (await session.scalars(select(Task.title).where(
            PLAN.is_(None), Task.audience_filter_json["unit"].as_string().is_not(None),
            Task.title.in_([row.title for row in added])))).all()):
        raise PlanError(f"Такие задачи уже поставлены вручную: {', '.join(sorted(set(same)))}")
    return added


async def preview(session: AsyncSession, people: dict[int, list[str]], plan: str, rows: list[Row]) -> tuple[str, str | None]:
    """Who gets what if the plan is loaded now, and a stamp of exactly this picture. Writes nothing."""
    added, seats = await missing(session, plan, rows), holders(people)
    if not added:
        return "Этот план уже загружен целиком. Добавлять нечего.", None
    groups: dict[tuple[int | None, str], list[Row]] = {}
    for row in added:
        uid = seats.get(row.seat) if row.seat else lead_of(row.unit, seats)
        groups.setdefault((uid, "" if uid else row.seat or UNITS[row.unit].seats[0]), []).append(row)
    names = {user.id: name_of(user) for user in await session.scalars(
        select(User).where(User.id.in_([uid for uid, _ in groups if uid])))}
    told, own, waiting = [], [], []
    for (uid, seat), items in groups.items():
        count = f"{len(items)}, первый срок {min(row.deadline for row in items):%d.%m}"
        if not uid:
            waiting.append(f"• {POSITIONS[seat][0]}: {count}")
        elif uid == seats.get("chair"):
            own.append(f"Ваши задачи, без сообщения: {count}")
        else:
            told.append(f"• {names.get(uid)}: {count}")
    parts = [f"План на полугодие, новых задач: {len(added)}. Пока ничего не загружено и не отправлено.",
             "\n".join(["Сразу получат одно сообщение со списком:", *told]) if told else "Сейчас сообщение не получит никто.",
             *own, *(["\n".join(["Ждут назначения, человек получит их вместе с должностью:", *waiting])] if waiting else [])]
    stamp = sha256(repr([(key, items) for key, items in groups.items()]).encode()).hexdigest()[:12]
    return "\n\n".join(parts), stamp


async def load_plan(session: AsyncSession, actor: User, people: dict[int, list[str]], now: datetime,
                    plan: str, rows: list[Row], stamp: str | None = None) -> tuple[list[Row], int]:
    """Add the missing rows. Returns them and how many tasks reached a person. The caller commits."""
    if "chair" not in people.get(actor.id, []):
        raise PlanError("План загружает председатель.")
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK})
    if stamp and (await preview(session, people, plan, rows))[1] != stamp:
        raise PlanError("С момента показа что-то изменилось. Пришлите файл ещё раз, я покажу свежий список.")
    added = await missing(session, plan, rows)
    # Only the chair is known here, so nobody gets a message per task: route() below sends one per person.
    alone = {actor.id: people[actor.id]}
    for row in added:
        task = await create_task(session, actor, alone, now, unit=row.unit, title=row.title, description=row.text,
                                 deadline=row.deadline, seat=row.seat, points=row.points, places=row.places)
        mark(task, plan=plan, row=row.number)
    await session.flush()
    return added, await route(session, people, holders(people).get("chair")) if added else 0
