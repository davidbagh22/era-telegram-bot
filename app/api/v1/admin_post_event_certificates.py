"""Mini App API for post-event certificate issuance (same flow as bot /event_certificates)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session, get_settings
from app.config import Settings
from app.database.event_experience import EventExperience
from app.database.models import Event, User
from app.services import post_event_certificate_service as service

router = APIRouter(prefix="/admin/events", tags=["admin-post-event-certificates"])


class CandidateOut(BaseModel):
    user_id: int
    name: str
    status: str
    eligible: bool
    selectable: bool
    attended: bool
    no_show: bool
    certificate_id: int | None = None
    certificate_status: str | None = None
    selected: bool = False


class ReviewOut(BaseModel):
    event_id: int
    event_title: str
    event_date: str
    ready: bool
    reason: str | None = None
    state: str | None = None
    rev: int = 0
    selected_count: int = 0
    candidates: list[CandidateOut] = Field(default_factory=list)
    helper: str


class SelectionIn(BaseModel):
    mode: Literal["toggle", "all", "none", "attended"]
    user_id: int | None = None


class ConfirmIn(BaseModel):
    rev: int = Field(..., ge=0)


class ConfirmOut(BaseModel):
    issued: list[str]
    already: list[str]
    skipped: list[str]


class DeliveryOut(BaseModel):
    sent: int
    pending: int
    skipped: int
    not_queued: int
    attention: list[str]


HELPER_READY = (
    "Отметьте, кому выдать сертификат за это мероприятие. "
    "Участникам ничего не уйдёт, пока вы не подтвердите выдачу. "
    "«Был» — присутствие подтверждено; «не был» — отмечено отсутствие. "
    "«Выбрать всех» не включает отсутствующих."
)
HELPER_AUTO = (
    "Кому отметили присутствие, сертификат уходит сам. "
    "Здесь можно выдать его тем, кого не отметили: участникам ничего не уйдёт, пока вы не подтвердите."
)
HELPER_NOT_READY = (
    "Выдача откроется после окончания мероприятия. "
    "Пока можно проверить явку и фото-подтверждения на этой карточке."
)
HELPER_EMPTY = (
    "Нет зарегистрированных участников, которым можно выдать сертификат. "
    "Проверьте список участников и статусы явки."
)


def _serialize_candidates(people: list[service.Candidate], selected: set[int]) -> list[CandidateOut]:
    return [
        CandidateOut(
            user_id=person.user_id,
            name=person.name,
            status=person.status,
            eligible=person.eligible,
            selectable=person.selectable,
            attended=person.attended,
            no_show=person.no_show,
            certificate_id=person.certificate_id,
            certificate_status=person.certificate_status,
            selected=person.user_id in selected and person.selectable,
        )
        for person in people
    ]


async def _event_or_404(session: AsyncSession, event_id: int) -> Event:
    event = await session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event_not_found")
    return event


async def _require_reviewer(
    session: AsyncSession,
    actor: User,
    settings: Settings,
    event: Event,
) -> None:
    if not await service.can_review(session, actor, settings, event):
        raise HTTPException(status_code=403, detail="post_event_certificates_denied")


@router.get("/{event_id}/post-event-certificates", response_model=ReviewOut)
async def read_post_event_certificates(
    event_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ReviewOut:
    """Open or create the review for this event. Does not send Telegram notices."""
    event = await _event_or_404(session, event_id)
    await _require_reviewer(session, user, settings, event)

    experience = await session.get(EventExperience, event.id)
    ended = service.event_ends_at(event, experience, settings.timezone) <= datetime.now(timezone.utc)
    if event.status in service.EXCLUDED_EVENT_STATUSES:
        return ReviewOut(
            event_id=event.id,
            event_title=event.title,
            event_date=event.event_date.isoformat(),
            ready=False,
            reason="Мероприятие отменено или ещё не опубликовано — выдача недоступна.",
            helper=HELPER_NOT_READY,
        )
    if not ended:
        return ReviewOut(
            event_id=event.id,
            event_title=event.title,
            event_date=event.event_date.isoformat(),
            ready=False,
            reason="Мероприятие ещё не закончилось.",
            helper=HELPER_NOT_READY,
        )

    row = await service.load_review(session, event.id)
    if row is None:
        # Create from the event card without bot notice spam.
        row = await service.ensure_review(session, event, source="miniapp", notify=False)
        if row is None:
            row = await service.load_review(session, event.id)

    people = await service.candidates(session, event.id)
    if row is None:
        return ReviewOut(
            event_id=event.id,
            event_title=event.title,
            event_date=event.event_date.isoformat(),
            ready=False,
            reason="Нет участников для выдачи сертификатов.",
            candidates=_serialize_candidates(people, set()),
            helper=HELPER_EMPTY,
        )

    value = row.value or {}
    selected = set(value.get("selected") or [])
    return ReviewOut(
        event_id=event.id,
        event_title=event.title,
        event_date=event.event_date.isoformat(),
        ready=True,
        state=str(value.get("state") or "open"),
        rev=int(value.get("rev") or 0),
        selected_count=len(selected),
        candidates=_serialize_candidates(people, selected),
        helper=HELPER_AUTO if value.get("auto") else HELPER_READY,
    )


@router.post("/{event_id}/post-event-certificates/selection", response_model=ReviewOut)
async def change_post_event_certificate_selection(
    event_id: int,
    payload: SelectionIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ReviewOut:
    event = await _event_or_404(session, event_id)
    await _require_reviewer(session, user, settings, event)
    try:
        await service.change_selection(session, user, settings, event_id, payload.mode, payload.user_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="post_event_certificates_denied") from exc
    except service.ReviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return await read_post_event_certificates(event_id, user, session, settings)


@router.post("/{event_id}/post-event-certificates/confirm", response_model=ConfirmOut)
async def confirm_post_event_certificates(
    event_id: int,
    payload: ConfirmIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ConfirmOut:
    """Issue selected certificates once. Delivery uses the existing outbox (no mass-send tool)."""
    event = await _event_or_404(session, event_id)
    await _require_reviewer(session, user, settings, event)
    try:
        result = await service.confirm(session, user, settings, event_id, payload.rev)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="post_event_certificates_denied") from exc
    except service.ReviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return ConfirmOut(issued=result.issued, already=result.already, skipped=result.skipped)


@router.get("/{event_id}/post-event-certificates/delivery", response_model=DeliveryOut)
async def read_post_event_certificate_delivery(
    event_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DeliveryOut:
    event = await _event_or_404(session, event_id)
    await _require_reviewer(session, user, settings, event)
    summary = await service.delivery_summary(session, event_id)
    return DeliveryOut(
        sent=summary.sent,
        pending=summary.pending,
        skipped=summary.skipped,
        not_queued=summary.not_queued,
        attention=summary.attention,
    )
