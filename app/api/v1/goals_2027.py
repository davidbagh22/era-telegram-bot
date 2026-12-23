"""H1 goals. No messaging, appointment changes, seed data or scheduler side effects."""
import re
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from aiogram import Bot
from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_bot, get_current_user, get_session, get_settings, require_approved_user
from app.api.feature_gate import require_feature
from app.config import Settings
from app.database.goals_2027_models import ConfirmedOutcome, CouncilMinutes, LeadershipAssessment, LeadershipSeat
from app.database.models import LeadershipReport, Task, User, UserOffice
from app.services import appointments_2027 as appointments
from app.services import council_minutes, leader_service, leadership_report_service
from app.services import department_chats as chats
from app.services import goals_2027 as goals
from app.services import leader_stats
from app.services.audit_service import audit
from app.services.authorization_service import is_full_admin
from app.database.recruitment_2027 import RecruitmentDelivery
from app.services.recruitment_2027 import queue_message
from app.services.feature_flags import Feature
from app.utils.constants import ApplicationStatus, TaskStatus
from app.services.goals_2027_plan import ANNUAL, END, POSITIONS, START, YEAR_END, YEREVAN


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
    leader = actor.id in people or is_full_admin(actor, settings, actor.telegram_id)
    # «ЭРА в цифрах» is for the leadership only; members still see the recruitment entry point.
    return {"as_of": now, "can_open": actor.id in people,
            "totals": await goals.base_metrics(session, now, public=True) if leader else None}


@router.get("/dashboard")
async def dashboard(session: Session, actor: Actor, people: Roster, now: Now, settings: Config) -> dict:
    data = await goals.dashboard(session, actor.id, people[actor.id], now)
    data["reviewees"] = []
    data["routes"] = await chats.available_routes(session, actor, settings)
    data["can_record"] = bool({"secretary", "chair"}.intersection(people[actor.id]))
    sessions = len(set(await session.scalars(select(CouncilMinutes.meeting_date).where(
        CouncilMinutes.meeting_date.between(START, YEAR_END), CouncilMinutes.decision.is_not(None)))))
    data["annual"] = [{"key": key, "title": label, "target": target,
                       "fact": sessions if key == "council" else None}
                      for key, (label, target) in ANNUAL.items()]
    if data["can_record"] or "deputy" in people[actor.id]:
        records = await session.scalars(
            select(CouncilMinutes).order_by(CouncilMinutes.meeting_date.desc(), CouncilMinutes.id.desc())
        )
        data["minutes"] = [{"id": m.id, "ref": m.reference, "date": m.meeting_date,
                            "data": m.data, "final": m.decision is not None, "task": m.task_id}
                           for m in records]
    if "chair" in people[actor.id]:
        data["executors"] = [{"id": uid, "name": f"{first} {last or ''}".strip()}
                             for uid, first, last in await session.execute(
                                 select(User.id, User.first_name, User.last_name).where(*goals.eligible())
                                 .order_by(User.first_name, User.id))]
    if "chair" in people[actor.id]:
        data["departments"] = await chats.preview(session, settings)
        username = settings.bot_username.strip().removeprefix("@")
        if not settings.dev_auth_enabled and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", username):
            data["picker_bot"] = username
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
    if data["can_review"] and data["reviewees"]:
        data["leaders"] = await leader_table(session, settings, people, data["reviewees"], now)
    team = leader_stats.deputies_of(people[actor.id], people)
    if team:
        data["team"] = await team_view(session, settings, people, team, now)
    if data["can_review"] and START <= now.date() <= END:
        first = now.date() - timedelta(days=now.weekday())
        reporting = await session.scalars(select(LeadershipReport).where(
            LeadershipReport.owner_id.in_(list(people)), LeadershipReport.period_start == first,
            LeadershipReport.submitted_at.is_not(None),
        ))
        sent = {r.owner_id: r for r in reporting}
        data["weekly"] = [{
            "name": person["name"],
            "result": sent[person["id"]].main_result if person["id"] in sent else None,
            "next": sent[person["id"]].next_priorities if person["id"] in sent else [],
            "help": sent[person["id"]].blocker_note if person["id"] in sent else None,
        } for person in data["reviewees"]]
    return data


async def leader_table(session: AsyncSession, settings: Settings, people: dict, reviewees: list[dict],
                       now: datetime) -> list[dict]:
    """Chair and deputy summary: measured part of the assessment per leader, weakest first."""
    subset = {p["id"]: people[p["id"]] for p in reviewees}
    measured = await leader_stats.measure(session, await leader_stats.since(session, settings, subset), now)
    saved = {a.user_id: goals.evaluate(a.ratings) for a in await session.scalars(select(LeadershipAssessment).where(
        LeadershipAssessment.user_id.in_(list(subset)), LeadershipAssessment.period_start == START))}
    rows = [leader_stats.row(p["id"], p["name"], p["roles"], measured[p["id"]], saved.get(p["id"]))
            for p in reviewees]
    return sorted(rows, key=lambda r: (-r["overdue"], r["hints"]["timing"] if r["hints"]["timing"] is not None
                                       else 101, r["name"]))


async def team_view(session: AsyncSession, settings: Settings, people: dict, team: list[tuple[int, str]],
                    now: datetime) -> list[dict]:
    """A department head sees the deputy's tasks and latest weekly report. Read-only except new tasks."""
    ids = [uid for uid, _ in team]
    who = await leader_stats.names(session, ids)
    measured = await leader_stats.measure(
        session, await leader_stats.since(session, settings, {uid: people[uid] for uid in ids}), now)
    result = []
    for uid, key in team:
        report = await session.scalar(select(LeadershipReport).where(
            LeadershipReport.owner_id == uid, LeadershipReport.submitted_at.is_not(None))
            .order_by(LeadershipReport.period_start.desc()).limit(1))
        tasks = await goals.my_tasks(session, uid, now)
        result.append({
            "id": uid, "name": who.get(uid, ""), "position": key, "title": POSITIONS[key][0],
            "tasks": {k: tasks[k] for k in ("week", "review", "late")},
            "report": report and {"start": report.period_start, "result": report.main_result,
                                  "next": report.next_priorities, "help": report.blocker_note},
            "stats": leader_stats.row(uid, who.get(uid, ""), people[uid], measured[uid], None),
        })
    return result


class TeamTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(default="", max_length=2000)
    deadline: datetime


@router.post("/team/{uid}/task")
async def team_task(uid: PositiveId, body: TeamTask, session: Session, actor: Actor, people: Roster,
                    now: Now) -> dict:
    """A department head assigns a task to their own deputy; the deputy gets one private notice."""
    team = dict(leader_stats.deputies_of(people[actor.id], people))
    if uid not in team:
        raise HTTPException(403, "deputy_required")
    due = body.deadline if body.deadline.tzinfo else body.deadline.replace(tzinfo=YEREVAN)
    if due <= now:
        raise HTTPException(422, "deadline_in_past")
    task = Task(creator_id=actor.id, assignee_id=uid, title=body.title.strip(),
                description=body.description.strip() or f"Задача от руководителя · {POSITIONS[team[uid]][0]}",
                deadline=due, status=TaskStatus.NEW, task_type="private", points=0,
                audience_filter_json={"from_head": leader_stats.head_of(team[uid])})
    session.add(task)
    await session.flush()
    deputy = await session.get(User, uid)
    local = due.astimezone(YEREVAN)
    queue_message(session, f"r27:headtask:{task.id}", deputy, "council_task",
                  f"Новая задача от руководителя департамента: {task.title}\n"
                  f"Срок: {local:%d.%m.%Y %H:%M} по Еревану. Подробности в Mini App, раздел «Руководство».")
    await audit(session, actor_id=actor.id, action="goals_2027.team_task", entity_type="task", entity_id=task.id)
    return {"id": task.id}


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
async def assessment(uid: PositiveId, session: Session, actor: Actor, people: Roster, settings: Config,
                     now: Now) -> dict:
    if actor.id != uid:
        require_reviewer(people, actor, uid)
    item = await session.get(LeadershipAssessment, (uid, START))
    result = {"assessment": goals.evaluate(item.ratings) if item else None}
    if actor.id != uid:
        measured = await leader_stats.measure(session, await leader_stats.since(session, settings, {uid: people[uid]}),
                                              now)
        result["hints"] = leader_stats.hints(measured[uid])
    return result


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
    previous = body.previous_id and await session.get(UserOffice, body.previous_id)
    current = body.appointment_id and await session.get(UserOffice, body.appointment_id)
    successor = current.user_id if current else None
    moved = created = 0
    if previous and previous.user_id != successor:
        moved = await appointments.handover(session, position, previous.user_id, successor, actor.id)
    if current and (not previous or previous.user_id != successor):
        created = await appointments.create_position_tasks(session, position, current.user_id, actor.id,
                                                          now.date())
        holder = await session.get(User, current.user_id)
        if holder:
            await appointments.welcome(session, position, holder, current.id)
    await audit(session, actor_id=actor.id, action="goals_2027.position_link",
                entity_type="office_assignment", entity_id=body.appointment_id,
                old_value={"assignment": body.previous_id},
                new_value={"position": position, "assignment": body.appointment_id,
                           "handed_over": moved, "tasks_created": created})
    return {"changed": True, "handed_over": moved, "tasks_created": created}


@router.post("/minutes")
async def add_minutes(body: council_minutes.Item, actor: Actor, session: Session, people: Roster, now: Now) -> dict:
    council_minutes.require_access(people[actor.id], write=True)
    record = await council_minutes.propose(session, body, actor, now)
    return {"id": record.id, "late": record.data["late"]}


@router.post("/minutes/{item_id}/decision")
async def approve_minutes(item_id: PositiveId, body: council_minutes.Decision, actor: Actor,
                          session: Session, people: Roster, now: Now) -> dict:
    if "chair" not in people[actor.id]:
        raise HTTPException(403, "chair_required")
    return await council_minutes.decide(session, item_id, actor, body, now)


@router.get("/minutes/{item_id}/pdf")
async def get_minutes_pdf(item_id: PositiveId, actor: Actor, session: Session, people: Roster) -> Response:
    council_minutes.require_access(people[actor.id])
    content = await session.scalar(select(CouncilMinutes.pdf).where(CouncilMinutes.id == item_id))
    if not content:
        raise HTTPException(404, "minutes_not_final")
    return Response(content, media_type="application/pdf", headers={
        "Cache-Control": "private, no-store", "Content-Disposition": f'attachment; filename="ERA-{item_id}-v1.pdf"',
    })


class Week(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    result: str = Field(min_length=1, max_length=1000)
    next_step: str = Field(min_length=1, max_length=500)
    help: str = Field(default="", max_length=1000)
    risk: bool = False


@router.post("/week")
async def save_week(body: Week, actor: Actor, session: Session, people: Roster, now: Now) -> dict:
    if not START <= now.date() <= END:
        raise HTTPException(409, "outside_period")
    start = now.date() - timedelta(days=now.weekday())
    await session.execute(select(User.id).where(User.id == actor.id).with_for_update())
    current = await session.scalar(select(LeadershipReport).where(
        LeadershipReport.owner_id == actor.id, LeadershipReport.period_start == start,
    ))
    if current and current.pulse_cycle_id is not None:
        raise HTTPException(409, "use_weekly_pulse")
    await leadership_report_service.submit_quick_report(
        session, owner_id=actor.id, period_start=start, period_end=min(END, start + timedelta(days=6)),
        status="red" if body.help else "green", main_result=body.result, next_priorities=[body.next_step],
        blocker_note=body.help or None, needs_help=bool(body.help),
    )
    if body.help or body.risk:
        # Serious risks and requests for help reach the deputy at once, once per week and author.
        name = f"{actor.first_name} {actor.last_name or ''}".strip()
        label = "Серьёзный риск" if body.risk else "Нужна помощь"
        for uid, roles in people.items():
            if "deputy" in roles and uid != actor.id:
                deputy = await session.get(User, uid)
                key = f"r27:risk:{actor.id}:{start}:{uid}"
                if deputy and not await session.scalar(select(RecruitmentDelivery.id).where(
                        RecruitmentDelivery.delivery_key == key)):
                    queue_message(session, key, deputy, "risk",
                                  f"{label} · {name}\n\n{body.help or body.result}\n\nСледующий шаг: {body.next_step}")
    return {"saved": True}


class DepartmentTask(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1, max_length=3500)
    deadline: datetime
    points: Literal[40, 80, 150, 200]
    capacity: int = Field(ge=1, le=50)
    revision: str = Field(min_length=32, max_length=32)


@router.post("/departments/{department_id}/task")
async def publish_task(department_id: PositiveId, body: DepartmentTask, actor: Actor, session: Session,
                       people: Roster, settings: Config, now: Now) -> dict:
    if not body.deadline.tzinfo or body.deadline <= now:
        raise HTTPException(422, "deadline_required")
    try:
        task = await leader_service.create_open_task(
            session, creator=actor, title=body.title, description=body.description, deadline=body.deadline,
            points=body.points, max_participants=body.capacity, settings=settings,
            department_route=(department_id, body.revision),
        )
    except PermissionError as exc:
        raise HTTPException(403, "department_unavailable") from exc
    except ValueError as exc:
        raise HTTPException(409, "binding_changed") from exc
    if not await leader_service.list_task_deliveries(session, task.id):
        raise HTTPException(409, "task_not_queued")
    return {"id": task.id}


class ExportPeriod(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: date
    end: date


@router.post("/export")
async def export_mine(body: ExportPeriod, actor: Actor, session: Session, now: Now,
                      bot: Annotated[Bot | None, Depends(get_bot)]) -> dict:
    """«Выгрузить»: PDF with results and Excel with every own task, sent to the requester's private chat."""
    from aiogram.types import BufferedInputFile

    from app.services import personal_export_2027 as export
    if body.end < body.start or (body.end - body.start).days > 366 or body.end > now.date() + timedelta(days=366):
        raise HTTPException(422, "invalid_period")
    if bot is None or not actor.telegram_id or actor.telegram_id <= 0:
        raise HTTPException(503, "bot_unavailable")
    tasks, items = await export.collect(session, actor, body.start, body.end)
    stamp = f"{body.start:%Y%m%d}-{body.end:%Y%m%d}"
    try:
        await bot.send_document(actor.telegram_id, BufferedInputFile(
            export.pdf(actor, body.start, body.end, tasks, items), filename=f"ERA-results-{stamp}.pdf"))
        await bot.send_document(actor.telegram_id, BufferedInputFile(
            export.excel(tasks), filename=f"ERA-tasks-{stamp}.xlsx"))
    except Exception as exc:  # noqa: BLE001 - report failure, the user can press again
        raise HTTPException(502, "export_not_delivered") from exc
    return {"sent": True, "tasks": len(tasks), "portfolio": len(items)}
