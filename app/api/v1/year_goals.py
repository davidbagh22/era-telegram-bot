"""Common counters, goals for the year and the ERA coefficient. For the 2027 leadership only."""
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from app.api.feature_gate import require_feature
from app.api.v1.goals_2027 import Actor, Config, Now, PositiveId, Roster, Session
from app.api.v1.leader_space import Body, Limited
from app.services import year_goals as year
from app.services.feature_flags import Feature

router = APIRouter(prefix="/year-goals", tags=["year-goals"],
                   dependencies=[Depends(require_feature(Feature.GOALS_2027))])
Amount = Annotated[int, Field(ge=1, le=100_000_000, strict=True)]
Level = Annotated[int, Field(ge=0, le=year.MAX, strict=True)]


class Contribution(Body):
    amount: Amount
    note: str = Field(default="", max_length=300)
    token: str = Field(min_length=8, max_length=40)


class Goal(Body):
    title: str = Field(min_length=3, max_length=120)
    unit: str = Field(default="", max_length=32)
    start: Level = 0
    target: Level


class NewGoal(Goal):
    owner: str = Field(max_length=24)


@asynccontextmanager
async def plain_words():
    try:
        yield
    except year.GoalDenied as exc:
        raise HTTPException(403, str(exc)) from exc
    except year.GoalError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("")
async def overview(session: Session, actor: Actor, people: Roster, settings: Config, now: Now) -> dict:
    return await year.overview(session, settings, actor.id, people, now)


@router.post("", dependencies=Limited)
async def create(body: NewGoal, session: Session, actor: Actor, people: Roster) -> dict:
    async with plain_words():
        return {"id": await year.save(session, actor, people, goal_id=None, **body.model_dump())}


@router.get("/{goal_id}")
async def history(goal_id: PositiveId, session: Session, actor: Actor, people: Roster) -> dict:
    async with plain_words():
        return await year.history(session, goal_id, actor.id, people)


@router.put("/{goal_id}", dependencies=Limited)
async def change(goal_id: PositiveId, body: Goal, session: Session, actor: Actor, people: Roster) -> dict:
    async with plain_words():
        return {"id": await year.save(session, actor, people, goal_id=goal_id, owner="", **body.model_dump())}


@router.delete("/{goal_id}", dependencies=Limited)
async def close(goal_id: PositiveId, session: Session, actor: Actor, people: Roster) -> dict:
    async with plain_words():
        await year.close(session, goal_id, actor, people)
    return {"closed": True}


@router.post("/{goal_id}/entries", dependencies=Limited)
async def add(goal_id: PositiveId, body: Contribution, session: Session, actor: Actor, people: Roster, now: Now) -> dict:
    async with plain_words():
        await year.add(session, goal_id, actor, now=now, **body.model_dump())
    return {"added": True}


@router.delete("/entries/{entry_id}", dependencies=Limited)
async def remove(entry_id: PositiveId, session: Session, actor: Actor, people: Roster) -> dict:
    async with plain_words():
        await year.remove(session, entry_id, actor, people)
    return {"removed": True}
