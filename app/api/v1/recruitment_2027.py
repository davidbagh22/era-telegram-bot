"""ERA 2027 selection in the Mini App. Launch requires the chair's preview key and confirmation."""
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel, Field
from urllib.parse import quote

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session, get_settings, require_approved_user
from app.api.feature_gate import require_feature
from app.config import Settings
from app.database.models import User
from app.services import recruitment_2027 as r
from app.services.audit_service import audit
from app.services.feature_flags import Feature
from app.services.goals_2027 import eligible
from app.utils.constants import ApplicationStatus

router = APIRouter(prefix="/recruitment-2027", tags=["recruitment-2027"],
                   dependencies=[Depends(require_feature(Feature.GOALS_2027))])


def clock() -> datetime:
    return datetime.now(timezone.utc)


def member(response: Response, user: User = Depends(get_current_user)) -> User:
    require_approved_user(user)
    if user.application_status != ApplicationStatus.APPROVED:
        raise HTTPException(403, "approved_membership_required")
    response.headers["Cache-Control"] = "private, no-store"
    return user


Session = Annotated[AsyncSession, Depends(get_session)]
Actor = Annotated[User, Depends(member)]
Config = Annotated[Settings, Depends(get_settings)]
Now = Annotated[datetime, Depends(clock)]
Id = Annotated[int, Path(gt=0)]
Role = Literal["projects", "projects_dep", "external", "external_dep", "community", "community_dep", "press",
               "people", "secretary", "legal"]


async def council(session: Session, settings: Config, actor: Actor) -> list[str]:
    roles = (await r.reviewers(session, settings)).get(actor.id, [])
    if not roles:
        raise HTTPException(403, "selection_access_required")
    return roles


Council = Annotated[list[str], Depends(council)]


def chair_only(roles: Council) -> list[str]:
    if "chair" not in roles:
        raise HTTPException(403, "chair_required")
    return roles


Chair = Annotated[list[str], Depends(chair_only)]


def fail(exc: r.RecruitmentError) -> HTTPException:
    return HTTPException(409, str(exc))


class Draft(BaseModel):
    campaign_id: int = Field(gt=0)
    answers: list[str] = Field(max_length=10)
    revision: int | None = Field(default=None, ge=0)
    name: str | None = Field(default=None, max_length=160)
    submit: bool = False
    terms: bool = False
    consent: bool = False
    reserve_consent: bool = False


class Text(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class Referral(BaseModel):
    campaign_id: int = Field(gt=0)
    position: Role
    user_id: int = Field(gt=0)


class Question(BaseModel):
    campaign_id: int = Field(gt=0)
    position: Role
    text: str = Field(min_length=1, max_length=1000)


class Review(BaseModel):
    status: Literal["interview", "recommended", "reserve", "rejected", "approved"] | None = None
    recused: bool = False
    interview_at: str | None = None
    scores: list[float] | None = None
    practice_marks: list[int] | None = None
    notes: str | None = Field(default=None, max_length=4000)
    feedback: str | None = Field(default=None, max_length=4000)


class Schedule(BaseModel):
    opens: datetime
    closes: datetime
    positions: list[Role] = Field(min_length=1)


class Launch(Schedule):
    key: str = Field(min_length=64, max_length=64)
    approved: Literal[True]
    confirm: Literal[True]


class Extend(BaseModel):
    positions: list[Role] = Field(min_length=1)
    key: str | None = Field(default=None, min_length=64, max_length=64)


class Confirm(BaseModel):
    confirm: Literal[True]


class Appointment(BaseModel):
    user_office_id: int = Field(gt=0)


@router.get("")
async def board(session: Session, settings: Config, actor: Actor, now: Now) -> dict:
    roles = (await r.reviewers(session, settings)).get(actor.id, [])
    campaign = await r.current(session)
    mine = await session.scalars(select(r.RecruitmentApplication).where(
        r.RecruitmentApplication.user_id == actor.id).order_by(r.RecruitmentApplication.id.desc()))
    vacancies = await r.vacancies(session, settings)
    vacant = {v["key"] for v in vacancies if v["vacant"]}
    shown = [p for p in (campaign.positions if campaign else []) if p in vacant]
    return {"chair": "chair" in roles, "reviewer": bool(roles), "now": now.isoformat(),
            "campaign": r.campaign_dict(campaign, now), "roles": vacancies, "menu": r.menu(shown),
            "questions": r.QUESTIONS, "criteria": r.CRITERIA, "answer_limit": r.ANSWER_LIMIT,
            "me": {"name": r.display_name(actor), "username": actor.username},
            "mine": [r.application_dict(a) for a in mine],
            "delivery_enabled": settings.recruitment_2027_delivery_enabled}


@router.put("/applications/{position}")
async def save(position: Role, body: Draft, session: Session, settings: Config, actor: Actor, now: Now) -> dict:
    try:
        app = await r.save(session, settings, actor, body.campaign_id, position, body.answers, submit=body.submit,
                           terms=body.terms, consent=body.consent, reserve_consent=body.reserve_consent, now=now,
                           revision=body.revision, name=body.name)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc
    except IntegrityError as exc:
        # A parallel submission from the bot or a second tap created the row first.
        raise HTTPException(409, "Заявка уже отправлена. Повторная заявка на эту должность не создаётся.") from exc
    return {"ok": True, "id": app.id, "status": app.status, "revision": app.revision, "number": f"{app.id:03d}"}


@router.post("/applications/{application_id}/withdraw")
async def withdraw(application_id: Id, session: Session, actor: Actor) -> dict:
    try:
        await r.withdraw(session, actor, application_id)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc
    return {"ok": True}


@router.post("/applications/{application_id}/practice")
async def practice(application_id: Id, body: Text, session: Session, actor: Actor, now: Now) -> dict:
    try:
        await r.submit_practice(session, actor, application_id, body.text, now)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc
    return {"ok": True}


@router.post("/recommend")
async def recommend(body: Referral, session: Session, actor: Actor, now: Now) -> dict:
    try:
        await r.recommend(session, actor, body.campaign_id, body.position, body.user_id, now)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc
    return {"ok": True}


@router.post("/question")
async def question(body: Question, session: Session, settings: Config, actor: Actor, now: Now) -> dict:
    try:
        await r.question(session, settings, actor, body.campaign_id, body.position, body.text, now)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc
    return {"ok": True}


@router.get("/people")
async def people(q: str, session: Session, actor: Actor) -> list[dict]:
    q = q.strip()
    if len(q) < 2:
        return []
    like = f"%{q}%"
    rows = await session.scalars(select(User).where(*eligible(), User.id != actor.id, or_(
        User.first_name.ilike(like), User.last_name.ilike(like))).order_by(User.first_name).limit(10))
    return [{"id": u.id, "name": f"{u.first_name} {u.last_name or ''}".strip()} for u in rows]


@router.get("/review")
async def review(session: Session, settings: Config, actor: Actor, roles: Council) -> dict:
    campaign = await r.current(session)
    cid = campaign and campaign.id
    return {"items": await r.review_queue(session, actor, cid, now=clock()),
            "delivery": await r.delivery_stats(session, cid),
            "documents": await r.document_stats(session, settings, clock()) if "chair" in roles else None}


@router.get("/review.xlsx")
async def review_xlsx(session: Session, actor: Actor, roles: Council) -> Response:
    campaign = await r.current(session)
    data = await r.export_xlsx(session, actor, campaign and campaign.id)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="ERA-selection-2027.xlsx"',
                             "Cache-Control": "private, no-store"})


@router.post("/applications/{application_id}/review")
async def assess(application_id: Id, body: Review, session: Session, actor: Actor, roles: Council,
                 now: Now) -> dict:
    try:
        app = await r.assess(session, actor, roles, application_id, body.model_dump(exclude_none=True), now)
    except (r.RecruitmentError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc
    await audit(session, actor_id=actor.id, action="recruitment2027.review", entity_type="era_recruitment_application",
                entity_id=app.id, new_value={"status": app.status, "recused": body.recused})
    return {"ok": True}


@router.post("/applications/{application_id}/appointed")
async def appointed(application_id: Id, body: Appointment, session: Session, actor: Actor, roles: Chair) -> dict:
    try:
        await r.link_appointment(session, application_id, body.user_office_id, actor)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc
    return {"ok": True}


@router.post("/applications/{application_id}/appoint")
async def appoint(application_id: Id, session: Session, settings: Config, actor: Actor, roles: Chair,
                  now: Now) -> dict:
    try:
        result = await r.appoint(session, settings, application_id, actor, now)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc
    await audit(session, actor_id=actor.id, action="recruitment2027.appointed",
                entity_type="era_recruitment_application", entity_id=application_id,
                new_value={"user_office_id": result["user_office_id"]})
    return {"ok": True, **result}


@router.get("/applications/{application_id}/pdf")
async def application_pdf(application_id: Id, session: Session, roles: Chair) -> Response:
    """The same PDF the chair received, rebuilt from the stored submission. Never a public link."""
    app = await session.get(r.RecruitmentApplication, application_id)
    if app is None or app.status == "draft" or app.submitted_at is None:
        raise HTTPException(404, "application_not_found")
    fallback = None
    if not app.snapshot:
        user = await session.get(User, app.user_id)
        fallback = {"name": r.display_name(user, app.applicant_name), "username": user.username,
                    "telegram_id": user.telegram_id}
    data, _, name = r.document(app, fallback)
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", "Cache-Control": "private, no-store"})


@router.post("/applications/{application_id}/redeliver")
async def redeliver(application_id: Id, body: Confirm, session: Session, actor: Actor, roles: Chair) -> dict:
    try:
        await r.redeliver(session, application_id)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc
    await audit(session, actor_id=actor.id, action="recruitment2027.redeliver",
                entity_type="era_recruitment_application", entity_id=application_id, new_value=None)
    return {"ok": True}


@router.post("/campaigns/{campaign_id}/extend")
async def extend(campaign_id: Id, body: Extend, session: Session, settings: Config, actor: Actor, roles: Chair,
                 now: Now) -> dict:
    try:
        shown = await r.extend(session, settings, campaign_id, list(body.positions), body.key, now)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc
    if body.key:
        await audit(session, actor_id=actor.id, action="recruitment2027.extend",
                    entity_type="era_recruitment_campaign", entity_id=campaign_id,
                    new_value={"positions": shown["positions"]})
    return shown


@router.post("/preview")
async def preview(body: Schedule, session: Session, settings: Config, roles: Chair) -> dict:
    try:
        return await r.preview(session, settings, list(body.positions), body.opens, body.closes)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc


@router.post("/launch")
async def launch(body: Launch, session: Session, settings: Config, actor: Actor, roles: Chair) -> dict:
    try:
        campaign = await r.launch(session, settings, actor, list(body.positions), body.opens, body.closes, body.key)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc
    await audit(session, actor_id=actor.id, action="recruitment2027.launch", entity_type="era_recruitment_campaign",
                entity_id=campaign.id, new_value={"positions": list(body.positions)})
    return {"ok": True, "id": campaign.id}


@router.post("/campaigns/{campaign_id}/cancel")
async def cancel(campaign_id: Id, body: Confirm, session: Session, actor: Actor, roles: Chair) -> dict:
    try:
        stopped = await r.cancel(session, campaign_id)
    except r.RecruitmentError as exc:
        raise fail(exc) from exc
    await audit(session, actor_id=actor.id, action="recruitment2027.cancel", entity_type="era_recruitment_campaign",
                entity_id=campaign_id, new_value={"stopped": stopped})
    return {"ok": True, "stopped": stopped}


@router.post("/campaigns/{campaign_id}/retry-failed")
async def retry_failed(campaign_id: Id, body: Confirm, session: Session, roles: Chair) -> dict:
    return {"ok": True, "requeued": await r.retry_failed(session, campaign_id)}
