"""H1 goals. No messaging, appointment changes, seed data or scheduler side effects."""
from datetime import date, datetime
from typing import Annotated, Literal

from aiogram import Bot
from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_bot, get_current_user, get_session, get_settings, require_approved_user
from app.api.feature_gate import require_feature
from app.config import Settings
from app.database.goals_2027_models import ConfirmedOutcome, LeadershipAssessment, LeadershipSeat
from app.database.models import User
from app.services import department_chats as chats
from app.services import goals_2027 as goals
from app.services.audit_service import audit
from app.services.feature_flags import Feature
from app.utils.constants import ApplicationStatus
from app.services.goals_2027_plan import END, POSITIONS, START, YEREVAN


def clock() -> datetime:
    return datetime.now(YEREVAN)


def member(response: Response, user: User = Depends(get_current_user)) -> User:
    require_approved_user(user)
    if user.application_status != ApplicationStatus.APPROVED:
        raise HTTPException(403, "approved_membership_required")
    response.headers["Cache-Control"] = "private, no-store"
    return user


router = APIRouter(
    prefix="/goals-2027", tags=["goals-2027"],
    dependencies=[Depends(require_feature(Feature.GOALS_2027))],
)

Session = Annotated[AsyncSession, Depends(get_session)]
Actor = Annotated[User, Depends(member)]
Now = Annotated[datetime, Depends(clock)]
Config = Annotated[Settings, Depends(get_settings)]
PositiveId = Annotated[int, Path(gt=0)]


async def active_roles(session: Session, settings: Config, now: Now, actor: Actor) -> dict[int, list[str]]:
    people = await goals.roster(session, settings, now.date())
    if actor.id not in people:
        raise HTTPException(403, "appointment_required")
    return people


Roster = Annotated[dict[int, list[str]], Depends(active_roles)]


@router.get("/community")
async def community(session: Session, actor: Actor, now: Now, settings: Config) -> dict:
    people = await goals.roster(session, settings, now.date())
    return {"as_of": now, "can_open": actor.id in people,
            "totals": await goals.base_metrics(session, now, public=True)}


@router.get("/dashboard")
async def dashboard(session: Session, actor: Actor, people: Roster, now: Now, settings: Config) -> dict:
    data = await goals.dashboard(session, actor.id, people[actor.id], now)
    data["reviewees"] = []
    if "chair" in people[actor.id]:
        data["departments"] = await chats.preview(session, settings)
        data["appointments"] = await goals.appointment_choices(session, actor.id, now.date())
        data["links"] = await goals.seat_links(session, settings)
        data["delivery_available"] = (settings.department_task_delivery_enabled and not settings.dev_auth_enabled
                                      and settings.feature_goals_2027 == "ALL")
    if data["can_review"]:
        rows = await session.execute(
            select(User.id, User.first_name, User.last_name).where(
                User.id.in_(list(people)), User.id != actor.id,
            ).order_by(User.first_name, User.id)
        )
        data["reviewees"] = [
            {"id": uid, "name": f"{first} {last or ''}".strip(), "roles": people[uid]}
            for uid, first, last in rows
        ]
    return data


def require_reviewer(people: dict, actor: User, uid: int) -> None:
    if not {"chair", "deputy"}.intersection(people[actor.id]):
        raise HTTPException(403, "reviewer_required")
    if uid not in people:
        raise HTTPException(404, "appointment_required")


Score = Annotated[int, Field(ge=0, le=100, strict=True)]


class Ratings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goals: Score
    quality: Score
    timing: Score
    growth: Score
    reports: Score


@router.get("/assessment/{uid}")
async def assessment(uid: PositiveId, session: Session, actor: Actor, people: Roster) -> dict:
    if actor.id != uid:
        require_reviewer(people, actor, uid)
    item = await session.get(LeadershipAssessment, (uid, START))
    return {"assessment": goals.evaluate(item.ratings) if item else None}


@router.put("/assessment/{uid}")
async def review(uid: PositiveId, body: Ratings, session: Session, actor: Actor, people: Roster) -> dict:
    require_reviewer(people, actor, uid)
    if actor.id == uid:
        raise HTTPException(403, "self_review_forbidden")
    await session.execute(select(User.id).where(User.id == uid).with_for_update())
    record = await session.get(LeadershipAssessment, (uid, START))
    if record is None:
        record = LeadershipAssessment(user_id=uid, period_start=START)
        session.add(record)
    record.ratings = body.model_dump()
    record.reviewer_id = actor.id
    # Never put individual scores in the general administration audit feed.
    await audit(session, actor_id=actor.id, action="goals_2027.assessed",
                entity_type="user", entity_id=uid)
    return goals.evaluate(record.ratings)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    occurred_on: date
    reach: int | None = Field(default=None, ge=0, le=2_147_483_647, strict=True)


Kind = Literal["projects", "initiatives", "partners", "international", "reach"]


@router.put("/outcomes/{kind}/{source_id}")
async def confirm(kind: Kind, source_id: PositiveId, body: Confirmation, session: Session,
                  actor: Actor, people: Roster, now: Now) -> dict:
    if "chair" not in people[actor.id]:
        raise HTTPException(403, "chair_required")
    if not START <= body.occurred_on <= min(now.date(), END) or (kind == "reach") != (body.reach is not None):
        raise HTTPException(422, "invalid_outcome")
    model, valid = goals.SOURCES[kind]
    source = await session.scalar(select(model.id).where(model.id == source_id, valid).with_for_update())
    if not source:
        raise HTTPException(404, "eligible_source_required")
    amount = body.reach if body.reach is not None else 1
    record = await session.get(ConfirmedOutcome, (kind, source_id))
    if record:
        if record.amount != amount or record.occurred_on != body.occurred_on:
            raise HTTPException(409, "revoke_before_correction")
        return {"changed": False}
    session.add(ConfirmedOutcome(kind=kind, source_id=source_id, amount=amount,
                                occurred_on=body.occurred_on, confirmed_by=actor.id))
    await audit(session, actor_id=actor.id, action="goals_2027.confirmed", entity_type=kind,
                entity_id=source_id, new_value=body.model_dump(mode="json"))
    return {"changed": True}


@router.delete("/outcomes/{kind}/{source_id}")
async def revoke(kind: Kind, source_id: PositiveId, session: Session, actor: Actor, people: Roster) -> dict:
    if "chair" not in people[actor.id]:
        raise HTTPException(403, "chair_required")
    record = await session.get(ConfirmedOutcome, (kind, source_id), with_for_update=True)
    if record is None:
        return {"changed": False}
    await session.delete(record)
    await audit(session, actor_id=actor.id, action="goals_2027.revoked", entity_type=kind, entity_id=source_id,
                old_value={"date": record.occurred_on.isoformat(), "amount": record.amount})
    return {"changed": True}


class Destination(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: str = Field(min_length=4, max_length=128)


class BindingAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(min_length=32, max_length=32)
    action: Literal["enable", "pause", "unbind"]


@router.post("/departments/{department_id}/chat")
async def connect_chat(department_id: PositiveId, body: Destination, session: Session, settings: Config,
                       actor: Actor, people: Roster, bot: Bot | None = Depends(get_bot)) -> dict:
    if "chair" not in people[actor.id]:
        raise HTTPException(403, "chair_required")
    try:
        chat_id, title = await chats.verify(bot, chats.telegram_target(body.target), settings)
        await chats.bind(session, actor, settings, department_id, chat_id, title)
    except chats.BindingError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"connected": True}


@router.patch("/departments/{department_id}/chat")
async def configure_chat(department_id: PositiveId, body: BindingAction, session: Session,
                         settings: Config, actor: Actor, people: Roster) -> dict:
    if "chair" not in people[actor.id]:
        raise HTTPException(403, "chair_required")
    try:
        await chats.change(session, actor, settings, department_id, body.revision, body.action)
    except chats.BindingError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"changed": True}


class AssignmentLink(BaseModel):
    model_config = ConfigDict(extra="forbid")
    appointment_id: int | None = Field(gt=0)
    previous_id: int | None = Field(gt=0)


@router.put("/positions/{position}")
async def link_position(position: str, body: AssignmentLink, session: Session, actor: Actor,
                        people: Roster, settings: Config, now: Now) -> dict:
    if "chair" not in people[actor.id] or position == "chair" or position not in POSITIONS:
        raise HTTPException(403, "chair_required")
    # Serialize chair decisions and compare the old mapping shown to the chair.
    await session.execute(select(User.id).where(User.id == actor.id).with_for_update())
    links = await goals.seat_links(session, settings)
    if links.get(position) != body.previous_id:
        raise HTTPException(409, "appointment_changed")
    if body.appointment_id is not None:
        choices = await goals.appointment_choices(session, actor.id, now.date())
        if body.appointment_id not in {option["id"] for option in choices}:
            raise HTTPException(409, "inactive_appointment")
        if any(key != position and value == body.appointment_id for key, value in links.items()):
            raise HTTPException(409, "appointment_in_use")
    if body.previous_id == body.appointment_id:
        return {"changed": False}
    record = await session.get(LeadershipSeat, position, with_for_update=True)
    if record is None:
        record = LeadershipSeat(position=position)
        session.add(record)
    record.appointment_id = body.appointment_id
    record.chair_id = actor.id
    await audit(session, actor_id=actor.id, action="goals_2027.position_link",
                entity_type="office_assignment", entity_id=body.appointment_id,
                old_value={"assignment": body.previous_id},
                new_value={"position": position, "assignment": body.appointment_id})
    return {"changed": True}
