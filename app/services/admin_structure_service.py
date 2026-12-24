"""Department structure editor — shared by the bot's "🏛 Редактор структуры"
flow (app/handlers/admin/management_ready.py) and the Mini App's admin
tools. Only Department.description is editable through this flow, matching
the bot's existing scope (Direction.description exists on the model but was
never exposed here — preserved intentionally, not an oversight).
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Department, User
from app.services.recruitment_2027 import DEPARTMENTS


class StructureError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(slots=True)
class DepartmentOut:
    id: int | None
    name: str
    description: str | None
    current: bool = True
    lead: str | None = None
    deputy: str | None = None


async def list_departments(session: AsyncSession) -> list[DepartmentOut]:
    departments = (await session.scalars(select(Department).order_by(Department.name))).all()
    return [DepartmentOut(id=d.id, name=d.name, description=d.description) for d in departments]


async def list_structure(session: AsyncSession, people: dict[int, list[str]]) -> list[DepartmentOut]:
    """Departments of 2027 with their leaders, then single positions, then departments of earlier years."""
    from app.services.department_chats import team_name
    names = {uid: f"{first} {last or ''}".strip() for uid, first, last in await session.execute(
        select(User.id, User.first_name, User.last_name).where(User.id.in_(people)))}
    seats = {seat: names.get(uid) for uid, held in people.items() for seat in held}
    rows = {team_name(d.name): d for d in await list_departments(session)}
    result = []
    for key, title in DEPARTMENTS:
        row = rows.pop(team_name(title), None) or DepartmentOut(id=None, name=title, description=None)
        row.name, row.lead, row.deputy = title, seats.get(key), seats.get(f"{key}_dep")
        result.append(row)
    for key, title in (("press", "Пресс-служба"), ("people", "Кадровое развитие"), ("secretary", "Секретарь Совета")):
        result.append(DepartmentOut(id=None, name=title, description=None, lead=seats.get(key)))
    for row in rows.values():
        row.current = False
    return result + list(rows.values())


async def update_department_description(
    session: AsyncSession, department_id: int, description: str
) -> Department:
    department = await session.get(Department, department_id)
    if department is None:
        raise StructureError("department_not_found")
    department.description = description.strip()[:3000]
    await session.flush()
    return department
