"""Leadership space: feed, tasks and requests, projects by direction. Seat holders only."""
from datetime import date, datetime, time as clock_time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.api.deps import get_current_user
from app.api.feature_gate import require_feature
from app.api.rate_limit import enforce_rate_limit
from app.api.v1.goals_2027 import Actor, Config, Now, PositiveId, Roster, Session
from app.database.models import User
from app.services import leader_access_2027 as access
from app.services import leader_space as space
from app.services.feature_flags import Feature
from app.services.goals_2027_plan import YEREVAN


async def limited(request: Request, user: User = Depends(get_current_user)) -> None:
    await enforce_rate_limit(request, key_prefix="leader_space", limit=40, window_seconds=60)


router = APIRouter(prefix="/leader-space", tags=["leader-space"],
                   dependencies=[Depends(require_feature(Feature.GOALS_2027))])
Limited = [Depends(limited)]


def local(value: datetime | None) -> datetime | None:
    """A time without a zone comes from the date picker and means Yerevan."""
    return value.replace(tzinfo=YEREVAN) if value and not value.tzinfo else value


When = Annotated[datetime, AfterValidator(local)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NewTask(Body):
    unit: str = Field(max_length=32)
    kind: Literal["task", "request"] = "task"
    title: str = Field(min_length=3, max_length=255)
    text: str = Field(default="", max_length=2000)
    deadline: When | None = None
    person_id: int | None = Field(default=None, gt=0)
    seat: str | None = Field(default=None, max_length=32)
    project_id: int | None = Field(default=None, gt=0)
    points: int = Field(default=0, ge=0, le=200)
    places: int | None = Field(default=None, ge=1, le=50)


class Step(Body):
    action: Literal["accept", "decline", "done", "approve", "return", "ask_move", "move", "move_yes", "move_no",
                    "assign", "cancel", "team_add", "team_remove"]
    text: str = Field(default="", max_length=2000)
    deadline: When | None = None
    person_id: int | None = Field(default=None, gt=0)


class Part(Body):
    unit: str = Field(max_length=32)
    what: str = Field(min_length=3, max_length=2000)
    deadline: When


class ProjectBody(Body):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=4000)
    day: date | None = None
    at: clock_time | None = None
    place: str = Field(default="", max_length=255)
    costs: str = Field(default="", max_length=500)
    parts: list[Part] = Field(min_length=1, max_length=len(space.UNITS))


class Reason(Body):
    text: str = Field(default="", max_length=2000)


class Person(Body):
    user_id: int = Field(gt=0)


async def guarded(call):
    try:
        return await call
    except space.SpaceDenied as exc:
        raise HTTPException(403, str(exc)) from exc
    except (space.SpaceError, access.SeatError) as exc:
        raise HTTPException(409, str(exc)) from exc


def chair_only(people: dict, actor: User) -> None:
    if "chair" not in people[actor.id]:
        raise HTTPException(403, "Назначает только председатель.")


@router.get("")
async def read(session: Session, settings: Config, actor: Actor, people: Roster, now: Now) -> dict:
    return await space.board(session, settings, actor, people, now)


@router.post("/tasks", dependencies=Limited)
async def create(body: NewTask, session: Session, actor: Actor, people: Roster, now: Now) -> dict:
    task = await guarded(space.create_task(
        session, actor, people, now, unit=body.unit, kind=body.kind, title=body.title, description=body.text,
        deadline=body.deadline, person_id=body.person_id, seat=body.seat, project_id=body.project_id,
        points=body.points, places=body.places))
    return {"id": task.id}


@router.post("/tasks/{task_id}", dependencies=Limited)
async def step(task_id: PositiveId, body: Step, session: Session, actor: Actor, people: Roster, now: Now) -> dict:
    task = await guarded(space.act(session, task_id, body.action, actor, people, now, text=body.text,
                                   deadline=body.deadline, person_id=body.person_id))
    return {"id": task.id, "status": task.status}


async def store(body: ProjectBody, session, actor, people, now, project_id=None) -> dict:
    project = await guarded(space.save_project(
        session, actor, people, now, title=body.title, description=body.description, day=body.day, at=body.at,
        place=body.place, costs=body.costs, parts=[p.model_dump() for p in body.parts], project_id=project_id))
    return {"id": project.id}


@router.post("/projects", dependencies=Limited)
async def add_project(body: ProjectBody, session: Session, actor: Actor, people: Roster, now: Now) -> dict:
    return await store(body, session, actor, people, now)


@router.put("/projects/{project_id}", dependencies=Limited)
async def edit_project(project_id: PositiveId, body: ProjectBody, session: Session, actor: Actor, people: Roster,
                       now: Now) -> dict:
    return await store(body, session, actor, people, now, project_id)


@router.post("/projects/{project_id}/launch", dependencies=Limited)
async def launch(project_id: PositiveId, session: Session, actor: Actor, people: Roster, now: Now) -> dict:
    return await guarded(space.launch_project(session, project_id, actor, people, now))


@router.post("/projects/{project_id}/close", dependencies=Limited)
async def close(project_id: PositiveId, body: Reason, session: Session, actor: Actor, people: Roster) -> dict:
    await guarded(space.close_project(session, project_id, actor, people, body.text))
    return {"ok": True}


@router.post("/seats/{position}", dependencies=Limited)
async def appoint(position: str, body: Person, session: Session, settings: Config, actor: Actor, people: Roster,
                  now: Now) -> dict:
    chair_only(people, actor)
    return await guarded(access.appoint_person(session, settings, position, body.user_id, actor, now.date()))


@router.post("/seats/{position}/end", dependencies=Limited)
async def end(position: str, session: Session, settings: Config, actor: Actor, people: Roster, now: Now) -> dict:
    chair_only(people, actor)
    await guarded(access.end_seat(session, settings, position, actor, now.date()))
    return {"ok": True}
