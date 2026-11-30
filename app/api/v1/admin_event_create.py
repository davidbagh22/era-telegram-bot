from __future__ import annotations

import logging
from datetime import date, datetime, time, timezone
from typing import Any, Literal

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import get_bot, get_current_user, get_session, get_settings
from app.config import Settings
from app.database.event_experience import EventExperience
from app.database.models import AuditLog, Event, EventRegistration, User
from app.services.audit_service import audit
from app.services.authorization_service import can_manage_events, is_full_admin
from app.services.event_poster_security import normalized_event_poster_mime
from app.services.event_service import event_local_today
from app.services.event_topic_lifecycle import utc_aware
from app.services.notification_service import broadcast_detailed
from app.services.event_publication_service import public_event_keyboard, publish_event_announcement, record_announcement_status
from app.services.general_topics_service import send_general_topic
from app.utils.constants import (
    EVENT_SCORING_PRESET_LABELS,
    EVENT_SCORING_PRESET_METRICS,
    ApplicationStatus,
    EventScoringPreset,
    EventStatus,
    RegistrationStatus,
)
from app.utils.deep_links import miniapp_event_url

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/events", tags=["admin-event-create"])


async def require_event_manager(
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> User:
    if not can_manage_events(user, settings, user.telegram_id):
        raise HTTPException(status_code=403, detail="event_reviewer_access_required")
    return user


async def require_full_admin(
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> User:
    if not is_full_admin(user, settings, user.telegram_id):
        raise HTTPException(status_code=403, detail="admin_access_required")
    return user


_RESTORABLE_EVENT_STATUSES = {
    EventStatus.DRAFT.value,
    EventStatus.PENDING_APPROVAL.value,
    EventStatus.APPROVED.value,
    EventStatus.PUBLISHED.value,
    EventStatus.REGISTRATION_OPEN.value,
    EventStatus.REGISTRATION_CLOSED.value,
    EventStatus.ACTIVE.value,
    EventStatus.COMPLETED.value,
    EventStatus.REPORT_SUBMITTED.value,
}


class EventScoringPresetOut(BaseModel):
    value: str
    label: str
    metrics: list[str]


@router.get("/scoring-presets", response_model=list[EventScoringPresetOut])
async def list_scoring_presets(
    _admin: User = Depends(require_event_manager),
) -> list[EventScoringPresetOut]:
    """Points/Ranks ToR section 17: the ready-made presets an admin picks
    from when creating an event, and what each one counts toward by
    default (editable per event via scoring_metrics on the draft)."""
    return [
        EventScoringPresetOut(
            value=preset.value,
            label=EVENT_SCORING_PRESET_LABELS[preset],
            metrics=list(EVENT_SCORING_PRESET_METRICS.get(preset, [])),
        )
        for preset in EventScoringPreset
    ]


# ---------------------------------------------------------------------------
# Backward-compatible one-shot creator. Existing clients keep working while
# the Mini App uses the resumable wizard endpoints below.
# ---------------------------------------------------------------------------


class AdminEventCreateIn(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(min_length=10, max_length=5000)
    event_date: date
    event_time: time
    location: str = Field(min_length=2, max_length=255)
    format: str = Field(min_length=2, max_length=100)
    participant_limit: int | None = Field(default=None, ge=1, le=5000)
    points_for_visit: int = Field(default=5, ge=0, le=200)
    needs_volunteers: bool = False
    additional_info: str | None = Field(default=None, max_length=5000)
    scoring_preset: EventScoringPreset = EventScoringPreset.STANDARD
    publish: bool = False


class AdminEventCreateOut(BaseModel):
    id: int
    title: str
    status: str
    event_date: str
    event_time: str
    location: str


@router.post("/create", response_model=AdminEventCreateOut)
async def create_event_from_admin(
    payload: AdminEventCreateIn,
    admin: User = Depends(require_event_manager),
    session: AsyncSession = Depends(get_session),
) -> AdminEventCreateOut:
    status = EventStatus.REGISTRATION_OPEN if payload.publish else EventStatus.DRAFT
    event = Event(
        title=payload.title.strip(),
        description=payload.description.strip(),
        event_date=payload.event_date,
        event_time=payload.event_time,
        location=payload.location.strip(),
        format=payload.format.strip(),
        participant_limit=payload.participant_limit,
        points_for_visit=payload.points_for_visit,
        needs_volunteers=payload.needs_volunteers,
        additional_info=payload.additional_info.strip() if payload.additional_info else None,
        status=status,
        created_by=admin.id,
        approved_by=admin.id if payload.publish else None,
        scoring_preset=payload.scoring_preset,
        scoring_metrics=EVENT_SCORING_PRESET_METRICS.get(payload.scoring_preset, []),
    )
    session.add(event)
    await session.flush()
    session.add(
        EventExperience(
            event_id=event.id,
            short_description=payload.description.strip(),
            full_description=payload.description.strip(),
            wizard_step=10 if payload.publish else 1,
            is_complete=payload.publish,
        )
    )
    await audit(
        session,
        actor_id=admin.id,
        action="event.created_from_admin",
        entity_type="event",
        entity_id=event.id,
        new_value={"status": str(status), "published": payload.publish},
    )
    return AdminEventCreateOut(
        id=event.id,
        title=event.title,
        status=event.status,
        event_date=event.event_date.isoformat(),
        event_time=event.event_time.isoformat(timespec="minutes"),
        location=event.location,
    )


# ---------------------------------------------------------------------------
# Resumable event wizard.
# ---------------------------------------------------------------------------


class EventDraftPatch(BaseModel):
    issue_certificate: bool | None = None
    creation_mode: Literal["wizard", "quick"] | None = None
    wizard_step: int | None = Field(default=None, ge=1, le=10)
    title: str | None = Field(default=None, max_length=255)
    short_description: str | None = Field(default=None, max_length=1000)
    full_description: str | None = Field(default=None, max_length=10000)
    project_id: int | None = None
    category: str | None = Field(default=None, max_length=100)

    event_date: date | None = None
    event_time: time | None = None
    end_time: time | None = None
    location: str | None = Field(default=None, max_length=255)
    address: str | None = Field(default=None, max_length=500)
    attendance_mode: Literal["offline", "online", "hybrid"] | None = None

    registration_required: bool | None = None
    participant_limit: int | None = Field(default=None, ge=1, le=5000)
    registration_close_at: datetime | None = None
    topic_close_at: datetime | None = None
    waitlist_enabled: bool | None = None
    registration_audience: str | None = Field(default=None, max_length=64)

    chat_url: str | None = Field(default=None, max_length=500)
    registration_url: str | None = Field(default=None, max_length=500)
    organizer: str | None = Field(default=None, max_length=255)
    participant_value: str | None = Field(default=None, max_length=5000)
    contact: str | None = Field(default=None, max_length=255)

    program: list[dict[str, Any]] | None = None
    participant_tasks: list[dict[str, Any]] | None = None
    points_for_visit: int | None = Field(default=None, ge=0, le=200)
    reminders: list[int] | None = None
    broadcast_enabled: bool | None = None
    broadcast_targets: list[str] | None = None
    scoring_preset: EventScoringPreset | None = None
    scoring_metrics: list[str] | None = None


class EventDraftOut(BaseModel):
    issue_certificate: bool | None = None
    creation_mode: str = "wizard"
    announcement_status: str = "not_requested"
    id: int
    status: str
    wizard_step: int
    is_complete: bool
    title: str
    short_description: str
    full_description: str
    project_id: int | None
    category: str | None
    event_date: str
    event_time: str
    end_time: str | None
    location: str
    address: str | None
    attendance_mode: str
    has_poster: bool
    show_in_public_listing: bool = True
    registration_required: bool
    participant_limit: int | None
    registration_close_at: str | None
    topic_close_at: str | None = None
    topic_closed_at: str | None = None
    topic_close_state: str = "open"
    waitlist_enabled: bool
    registration_audience: str
    chat_url: str | None
    registration_url: str | None = None
    organizer: str | None
    participant_value: str | None
    contact: str | None
    program: list[dict[str, Any]]
    participant_tasks: list[dict[str, Any]]
    points_for_visit: int
    reminders: list[int]
    broadcast_enabled: bool
    broadcast_targets: list[str]
    broadcast_estimate: int
    scoring_preset: str
    scoring_metrics: list[str]


async def _experience(session: AsyncSession, event: Event) -> EventExperience:
    item = await session.get(EventExperience, event.id)
    if item is None:
        item = EventExperience(event_id=event.id)
        session.add(item)
        await session.flush()
    return item


async def _broadcast_estimate(session: AsyncSession, experience: EventExperience) -> int:
    if not experience.broadcast_enabled:
        return 0
    targets = set(experience.broadcast_targets or [])
    if not targets.intersection({"bot", "all", "bot_and_chat"}):
        return 0
    return int(
        await session.scalar(
            select(func.count(User.id)).where(
                User.application_status == ApplicationStatus.APPROVED,
                User.is_blocked.is_(False),
                User.is_archived.is_(False),
            )
        )
        or 0
    )


async def _draft_out(session: AsyncSession, event: Event, experience: EventExperience) -> EventDraftOut:
    return EventDraftOut(
        issue_certificate=experience.issue_certificate,
        creation_mode=experience.creation_mode,
        announcement_status=experience.announcement_status,
        id=event.id,
        status=event.status,
        wizard_step=experience.wizard_step,
        is_complete=experience.is_complete,
        title=event.title,
        short_description=experience.short_description or event.description or "",
        full_description=experience.full_description or event.description or "",
        project_id=event.project_id,
        category=experience.category,
        event_date=event.event_date.isoformat(),
        event_time=event.event_time.isoformat(timespec="minutes"),
        end_time=experience.end_time.isoformat(timespec="minutes") if experience.end_time else None,
        location=event.location,
        address=experience.address,
        attendance_mode=experience.attendance_mode,
        has_poster=bool(experience.poster_bytes),
        show_in_public_listing=bool(experience.show_in_public_listing),
        registration_required=experience.registration_required,
        participant_limit=event.participant_limit,
        registration_close_at=(experience.registration_close_at.isoformat() if experience.registration_close_at else None),
        topic_close_at=(experience.topic_close_at.isoformat() if experience.topic_close_at else None),
        topic_closed_at=(experience.topic_closed_at.isoformat() if experience.topic_closed_at else None),
        topic_close_state=experience.topic_close_state or "open",
        waitlist_enabled=experience.waitlist_enabled,
        registration_audience=experience.registration_audience,
        chat_url=experience.chat_url,
        registration_url=getattr(experience, "registration_url", None),
        organizer=experience.organizer,
        participant_value=experience.participant_value,
        contact=experience.contact,
        program=list(experience.program or []),
        participant_tasks=list(experience.participant_tasks or []),
        points_for_visit=event.points_for_visit,
        reminders=list(experience.reminders or []),
        broadcast_enabled=experience.broadcast_enabled,
        broadcast_targets=list(experience.broadcast_targets or []),
        broadcast_estimate=await _broadcast_estimate(session, experience),
        scoring_preset=event.scoring_preset,
        scoring_metrics=list(event.scoring_metrics or []),
    )


async def _managed_event(session: AsyncSession, event_id: int) -> Event:
    event = await session.scalar(select(Event).where(Event.id == event_id).with_for_update())
    if event is None:
        raise HTTPException(status_code=404, detail="event_not_found")
    return event


class EventDraftCreateIn(BaseModel):
    creation_mode: Literal["wizard", "quick"] = "wizard"


@router.post("/drafts", response_model=EventDraftOut)
async def create_event_draft(
    admin: User = Depends(require_event_manager),
    session: AsyncSession = Depends(get_session),
    payload: EventDraftCreateIn | None = None,
) -> EventDraftOut:
    today = event_local_today()
    event = Event(
        title="Новое мероприятие",
        description="",
        event_date=today,
        event_time=time(hour=12),
        location="",
        format="Событие",
        participant_limit=None,
        points_for_visit=0,
        needs_volunteers=False,
        status=EventStatus.DRAFT,
        created_by=admin.id,
    )
    session.add(event)
    await session.flush()
    mode = payload.creation_mode if payload else "wizard"
    experience = EventExperience(event_id=event.id, wizard_step=1, is_complete=False,
                                 creation_mode=mode, registration_required=mode != "quick")
    session.add(experience)
    await session.flush()
    await audit(
        session,
        actor_id=admin.id,
        action="event.draft_created",
        entity_type="event",
        entity_id=event.id,
    )
    return await _draft_out(session, event, experience)


@router.get("/drafts", response_model=list[EventDraftOut])
async def list_event_drafts(
    admin: User = Depends(require_event_manager),
    session: AsyncSession = Depends(get_session),
) -> list[EventDraftOut]:
    events = list(
        (
            await session.scalars(
                select(Event)
                .where(Event.status == EventStatus.DRAFT, Event.created_by == admin.id)
                .order_by(Event.updated_at.desc())
            )
        ).all()
    )
    result: list[EventDraftOut] = []
    for event in events:
        result.append(await _draft_out(session, event, await _experience(session, event)))
    return result


@router.get("/{event_id}/draft", response_model=EventDraftOut)
async def read_event_draft(
    event_id: int,
    _admin: User = Depends(require_event_manager),
    session: AsyncSession = Depends(get_session),
) -> EventDraftOut:
    event = await _managed_event(session, event_id)
    return await _draft_out(session, event, await _experience(session, event))


class EventListingPatch(BaseModel):
    visible: bool


@router.patch("/{event_id}/listing", response_model=EventDraftOut)
async def set_event_public_listing(
    event_id: int,
    payload: EventListingPatch,
    admin: User = Depends(require_event_manager),
    session: AsyncSession = Depends(get_session),
) -> EventDraftOut:
    """Reversible discovery-only switch; no publish, notifications or data deletion.

    Registrations, attendance, personal history, points and direct event links
    remain intact. A manager may restore the listing with visible=True.
    """
    event = await _managed_event(session, event_id)
    if event.status in {EventStatus.DRAFT, EventStatus.PENDING_APPROVAL}:
        raise HTTPException(status_code=409, detail="event_not_public")
    experience = await _experience(session, event)
    old_visible = bool(experience.show_in_public_listing)
    if old_visible != payload.visible:
        experience.show_in_public_listing = payload.visible
        await audit(
            session,
            actor_id=admin.id,
            action="event.public_listing_visibility_changed",
            entity_type="event",
            entity_id=event.id,
            old_value={"visible": old_visible},
            new_value={"visible": payload.visible},
        )
    return await _draft_out(session, event, experience)


async def _notify_changed_event(
    bot: Bot | None,
    settings: Settings,
    session: AsyncSession,
    event: Event,
    changes: list[str],
) -> None:
    if bot is None or not changes:
        return
    rows = await session.execute(
        select(User.telegram_id)
        .join(EventRegistration, EventRegistration.user_id == User.id)
        .where(
            EventRegistration.event_id == event.id,
            EventRegistration.status.in_(
                [RegistrationStatus.REGISTERED, RegistrationStatus.WILL_COME, RegistrationStatus.WAITLIST]
            ),
        )
    )
    recipients = [int(value) for value in rows.scalars().all() if value]
    url = miniapp_event_url(settings.effective_miniapp_url, event.id)
    markup = (
        InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Открыть мероприятие", web_app=WebAppInfo(url=url))]]
        )
        if url
        else None
    )
    text = "⚡ Изменились детали мероприятия\n\n" + event.title + "\n\n" + "\n".join(f"• {item}" for item in changes)
    await send_general_topic(bot, settings, "announcements", text,
                             reply_markup=await _public_keyboard(bot, settings, event))
    await broadcast_detailed(bot, recipients, text, reply_markup=markup)


@router.patch("/{event_id}/draft", response_model=EventDraftOut)
async def save_event_draft_step(
    event_id: int,
    payload: EventDraftPatch,
    _admin: User = Depends(require_event_manager),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
    bot: Bot | None = Depends(get_bot),
) -> EventDraftOut:
    event = await _managed_event(session, event_id)
    # Serialize schedule edits with the topic-closing worker, and refresh any
    # previously loaded experience before checking its current close state.
    experience = await session.scalar(
        select(EventExperience)
        .where(EventExperience.event_id == event_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if experience is None:
        experience = await _experience(session, event)
    was_public = event.status != EventStatus.DRAFT
    changes: list[str] = []

    if payload.creation_mode is not None and not was_public:
        experience.creation_mode = payload.creation_mode

    if payload.issue_certificate is not None:
        experience.issue_certificate = payload.issue_certificate
    if payload.title is not None:
        event.title = payload.title.strip() or event.title
    if payload.short_description is not None:
        experience.short_description = payload.short_description.strip()
    if payload.full_description is not None:
        experience.full_description = payload.full_description.strip()
        event.description = payload.full_description.strip()
    if payload.project_id is not None:
        event.project_id = payload.project_id
    if payload.category is not None:
        experience.category = payload.category.strip() or None

    if payload.event_date is not None and payload.event_date != event.event_date:
        event.event_date = payload.event_date
        changes.append(f"Новая дата: {event.event_date.strftime('%d.%m.%Y')}")
    if payload.event_time is not None and payload.event_time != event.event_time:
        event.event_time = payload.event_time
        changes.append(f"Новое время: {event.event_time.strftime('%H:%M')}")
    if payload.end_time is not None:
        experience.end_time = payload.end_time
    if payload.location is not None and payload.location.strip() != event.location:
        event.location = payload.location.strip()
        changes.append(f"Новое место: {event.location}")
    if payload.address is not None:
        experience.address = payload.address.strip() or None
    if payload.attendance_mode is not None:
        experience.attendance_mode = payload.attendance_mode
        event.format = {"offline": "Офлайн", "online": "Онлайн", "hybrid": "Гибрид"}[payload.attendance_mode]

    if payload.registration_required is not None:
        experience.registration_required = payload.registration_required
    if "participant_limit" in payload.model_fields_set:
        event.participant_limit = payload.participant_limit
    if "registration_close_at" in payload.model_fields_set:
        experience.registration_close_at = payload.registration_close_at
    if "topic_close_at" in payload.model_fields_set:
        if payload.topic_close_at is not None:
            closing_at = utc_aware(payload.topic_close_at)
            if closing_at <= datetime.now(timezone.utc) and (
                experience.topic_close_at is None or utc_aware(experience.topic_close_at) != closing_at
            ):
                raise HTTPException(status_code=422, detail="topic_close_time_must_be_future")
            if experience.topic_close_state == "closed":
                raise HTTPException(status_code=409, detail="topic_already_closed_reopen_first")
            experience.topic_close_at = closing_at
        else:
            experience.topic_close_at = None
    if payload.waitlist_enabled is not None:
        experience.waitlist_enabled = payload.waitlist_enabled
    if payload.registration_audience is not None:
        experience.registration_audience = payload.registration_audience

    if "chat_url" in payload.model_fields_set:
        experience.chat_url = payload.chat_url.strip() if payload.chat_url else None
    if "registration_url" in payload.model_fields_set:
        value = (payload.registration_url or "").strip()
        if value and (not value.startswith("https://") or any(char.isspace() for char in value)):
            raise HTTPException(status_code=422, detail="registration_url_invalid")
        experience.registration_url = value or None
        if value:
            experience.registration_required = False
    if "organizer" in payload.model_fields_set:
        experience.organizer = payload.organizer.strip() if payload.organizer else None
    if "participant_value" in payload.model_fields_set:
        experience.participant_value = payload.participant_value.strip() if payload.participant_value else None
    if "contact" in payload.model_fields_set:
        experience.contact = payload.contact.strip() if payload.contact else None

    if payload.program is not None:
        experience.program = payload.program
    if payload.participant_tasks is not None:
        experience.participant_tasks = payload.participant_tasks
    if payload.points_for_visit is not None:
        event.points_for_visit = payload.points_for_visit
    if payload.scoring_preset is not None:
        event.scoring_preset = payload.scoring_preset
        # Refill scoring_metrics from the new preset's default -- unless
        # this same request also explicitly sets scoring_metrics, in which
        # case that explicit value (the admin's own edit) wins.
        if payload.scoring_metrics is None:
            event.scoring_metrics = list(EVENT_SCORING_PRESET_METRICS.get(payload.scoring_preset, []))
    if payload.scoring_metrics is not None:
        event.scoring_metrics = payload.scoring_metrics
    if payload.reminders is not None:
        experience.reminders = sorted({max(5, int(value)) for value in payload.reminders})
    if payload.broadcast_enabled is not None:
        experience.broadcast_enabled = payload.broadcast_enabled
    if payload.broadcast_targets is not None:
        experience.broadcast_targets = list(dict.fromkeys(payload.broadcast_targets))
    if payload.wizard_step is not None:
        experience.wizard_step = payload.wizard_step

    await session.flush()
    result = await _draft_out(session, event, experience)
    if was_public and changes:
        from app.services.google_calendar_sync_service import enqueue_calendar_sync
        await enqueue_calendar_sync(session, event.id)
        # Never announce details that have not been committed to the database.
        # A repeated identical PATCH will have an empty changes list.
        await session.commit()
        try:
            await _notify_changed_event(bot, settings, session, event, changes)
        except Exception:
            logger.exception("Event %s saved; change notification failed", event.id)
    return result


@router.get("/{event_id}/poster/preview")
async def read_admin_event_poster_preview(
    event_id: int,
    _admin: User = Depends(require_event_manager),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Authenticated editor preview; never expose unpublished bytes via public URLs."""
    event = await session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event_poster_not_found")
    experience = await session.get(EventExperience, event_id)
    if experience is None or not experience.poster_bytes:
        raise HTTPException(status_code=404, detail="event_poster_not_found")
    poster_mime = normalized_event_poster_mime(experience.poster_content_type)
    if poster_mime is None:
        raise HTTPException(status_code=404, detail="event_poster_not_found")
    return Response(
        content=experience.poster_bytes,
        media_type=poster_mime,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/{event_id}/poster", response_model=EventDraftOut)
async def upload_event_poster(
    event_id: int,
    file: UploadFile = File(...),
    _admin: User = Depends(require_event_manager),
    session: AsyncSession = Depends(get_session),
) -> EventDraftOut:
    event = await _managed_event(session, event_id)
    if file.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(status_code=422, detail="poster_must_be_image")
    content = await file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="poster_too_large")
    valid_image = (
        (file.content_type == "image/jpeg" and content.startswith(b"\xff\xd8\xff"))
        or (file.content_type == "image/png" and content.startswith(b"\x89PNG\r\n\x1a\n"))
        or (file.content_type == "image/webp" and content.startswith(b"RIFF") and content[8:12] == b"WEBP")
    )
    if not valid_image:
        raise HTTPException(status_code=422, detail="poster_invalid_image")
    experience = await _experience(session, event)
    experience.poster_bytes = content
    experience.poster_content_type = file.content_type
    return await _draft_out(session, event, experience)


@router.post("/{event_id}/poster/remove", response_model=EventDraftOut)
async def remove_event_poster(
    event_id: int,
    _admin: User = Depends(require_event_manager),
    session: AsyncSession = Depends(get_session),
) -> EventDraftOut:
    event = await _managed_event(session, event_id)
    experience = await _experience(session, event)
    experience.poster_bytes = None
    experience.poster_content_type = None
    return await _draft_out(session, event, experience)


def _ensure_publish_description(event: Event, experience: EventExperience) -> None:
    """Use the card description when the optional long description is empty.

    The wizard asks for both fields, but a complete short description should
    not prevent publication with an opaque missing:full_description error.
    """
    full = (experience.full_description or "").strip() or (event.description or "").strip()
    short = (experience.short_description or "").strip()
    if not full and short:
        full = short
    if full:
        experience.full_description = full
        event.description = full


def _validate_publish(event: Event, experience: EventExperience) -> list[str]:
    missing: list[str] = []
    if not event.title.strip() or event.title == "Новое мероприятие":
        missing.append("title")
    if not (experience.full_description or event.description or "").strip():
        missing.append("full_description")
    if not event.location.strip():
        missing.append("location")
    if experience.registration_required and event.participant_limit is not None and event.participant_limit < 1:
        missing.append("participant_limit")
    return missing


async def _public_keyboard(bot: Bot, settings: Settings, event: Event):
    return await public_event_keyboard(bot, settings, event)


async def _publish_broadcast(bot, settings, session, event, experience) -> bool:
    return await publish_event_announcement(bot, settings, session, event, experience)


async def _deliver_publication(bot, settings, session, event, experience) -> None:
    event_id = event.id
    try:
        delivered = await _publish_broadcast(bot, settings, session, event, experience)
        await record_announcement_status(session, event.id, bool(delivered))
        await session.commit()
    except Exception:
        await session.rollback()
        logger.exception("Event %s saved; public announcement awaits retry", event_id)
    await session.refresh(event)
    await session.refresh(experience)


async def _dispatch_publication(bot, settings, session, event, experience, background_tasks):
    if background_tasks is None:
        await _deliver_publication(bot, settings, session, event, experience)
    else:
        from app.services.event_publication_service import deliver_event_announcement
        # Persisted pending status is the outbox; scheduler recovers if this
        # process exits before the response background task starts.
        background_tasks.add_task(deliver_event_announcement, bot, settings,
            async_sessionmaker(session.bind, expire_on_commit=False), event.id)


@router.post("/{event_id}/publish", response_model=EventDraftOut)
async def publish_event(
    event_id: int,
    admin: User = Depends(require_event_manager),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
    bot: Bot | None = Depends(get_bot),
    background_tasks: BackgroundTasks = None,
    project_topic: bool = False,
) -> EventDraftOut:
    event = await _managed_event(session, event_id)
    experience = await _experience(session, event)
    if event.status in {EventStatus.CANCELLED, EventStatus.COMPLETED}:
        raise HTTPException(status_code=409, detail="event_not_publishable")
    if experience.is_complete and event.status != EventStatus.DRAFT:
        if experience.announcement_status == "pending":
            await session.commit()
            await _dispatch_publication(bot, settings, session, event, experience, background_tasks)
        return await _draft_out(session, event, experience)
    _ensure_publish_description(event, experience)
    missing = _validate_publish(event, experience)
    if missing:
        raise HTTPException(status_code=422, detail="missing:" + ",".join(missing))
    event.status = EventStatus.REGISTRATION_OPEN if experience.registration_required else EventStatus.PUBLISHED
    event.approved_by = admin.id
    experience.wizard_step = 10
    experience.is_complete = True
    if project_topic:
        if experience.issue_certificate is None:
            experience.issue_certificate = False
        experience.broadcast_targets = list(dict.fromkeys([*(experience.broadcast_targets or []), "project_topic"]))
    experience.announcement_status = "pending"
    await session.flush()
    await audit(
        session,
        actor_id=admin.id,
        action="event.published_from_wizard",
        entity_type="event",
        entity_id=event.id,
        new_value={"status": str(event.status)},
    )
    from app.services.google_calendar_sync_service import enqueue_calendar_sync
    await enqueue_calendar_sync(session, event.id)
    # The outbox and event become durable before contacting Telegram.
    await session.commit()
    await _dispatch_publication(bot, settings, session, event, experience, background_tasks)
    return await _draft_out(session, event, experience)


@router.post("/{event_id}/cancel", response_model=EventDraftOut)
async def cancel_event(
    event_id: int,
    admin: User = Depends(require_full_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
    bot: Bot | None = Depends(get_bot),
) -> EventDraftOut:
    event = await _managed_event(session, event_id)
    experience = await _experience(session, event)
    if event.status == EventStatus.CANCELLED:
        return await _draft_out(session, event, experience)
    previous_status = str(event.status)
    was_public = event.status not in {EventStatus.DRAFT, EventStatus.PENDING_APPROVAL}
    notify_cancellation = was_public and event.status not in {
        EventStatus.COMPLETED,
        EventStatus.REPORT_SUBMITTED,
    }
    event.status = EventStatus.CANCELLED
    await session.flush()
    await audit(
        session,
        actor_id=admin.id,
        action="event.cancelled",
        entity_type="event",
        entity_id=event.id,
        old_value={
            "status": previous_status,
            "title": event.title,
        },
        new_value={"status": str(event.status)},
    )
    if was_public:
        from app.services.google_calendar_sync_service import enqueue_calendar_sync
        await enqueue_calendar_sync(session, event.id)
    result = await _draft_out(session, event, experience)
    await session.commit()
    if notify_cancellation:
        try:
            await _notify_changed_event(bot, settings, session, event, ["Мероприятие отменено"])
        except Exception:
            logger.exception("Event %s cancelled; notification failed", event.id)
    return result


@router.post("/{event_id}/restore", response_model=EventDraftOut)
async def restore_event(
    event_id: int,
    admin: User = Depends(require_full_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
    bot: Bot | None = Depends(get_bot),
) -> EventDraftOut:
    event = await _managed_event(session, event_id)
    experience = await _experience(session, event)
    if event.status != EventStatus.CANCELLED:
        raise HTTPException(status_code=409, detail="event_not_cancelled")

    last_cancel = await session.scalar(
        select(AuditLog)
        .where(
            AuditLog.entity_type == "event",
            AuditLog.entity_id == event.id,
            AuditLog.action == "event.cancelled",
        )
        .order_by(AuditLog.id.desc())
        .limit(1)
    )
    old_data = last_cancel.old_value if last_cancel and isinstance(last_cancel.old_value, dict) else {}
    recorded_status = old_data.get("status")
    if isinstance(recorded_status, str) and recorded_status in _RESTORABLE_EVENT_STATUSES:
        restored_status = recorded_status
    elif experience.is_complete:
        restored_status = (
            EventStatus.REGISTRATION_OPEN.value
            if experience.registration_required
            else EventStatus.PUBLISHED.value
        )
    else:
        restored_status = EventStatus.DRAFT.value

    event.status = EventStatus(restored_status)
    is_public = event.status not in {EventStatus.DRAFT, EventStatus.PENDING_APPROVAL}
    notify_restoration = is_public and event.status not in {
        EventStatus.COMPLETED,
        EventStatus.REPORT_SUBMITTED,
    }
    await session.flush()
    await audit(
        session,
        actor_id=admin.id,
        action="event.restored",
        entity_type="event",
        entity_id=event.id,
        old_value={"status": str(EventStatus.CANCELLED)},
        new_value={"status": str(event.status)},
    )
    if is_public:
        from app.services.google_calendar_sync_service import enqueue_calendar_sync
        await enqueue_calendar_sync(session, event.id)
    result = await _draft_out(session, event, experience)
    await session.commit()
    if notify_restoration:
        try:
            await _notify_changed_event(bot, settings, session, event, ["Мероприятие восстановлено"])
        except Exception:
            logger.exception("Event %s restored; notification failed", event.id)
    return result
