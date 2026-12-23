"""Human-confirmed event certificates; no implicit awards or external sends."""
import asyncio
import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy import select, text

from app.database.certificate_models import CertificateIssue
from app.database.models import Event, EventRegistration, PortfolioItem, User
from app.services.audit_service import audit
from app.services.staff_access_service import can_operate_queue
from app.utils.constants import ApplicationStatus, RegistrationStatus

TEMPLATE_VERSION = "era-event-v2"
DEFAULT_PARTICIPATION_SIGNATORY = "Багдасарян Д.С."


async def require_issuer(session, actor, settings):
    if not await can_operate_queue(session, actor, settings, "portfolio.review"):
        raise PermissionError("certificate_access_denied")


async def _lock(session, key):
    if session.bind.dialect.name == "postgresql":
        lock = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "big", signed=True)
        await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock})


async def certificate_snapshot(session, user_id, event_id, signatory, *,
                               allowed_statuses=(RegistrationStatus.ATTENDED,)):
    signatory = (signatory or "").strip()
    if not 3 <= len(signatory) <= 150 or "\n" in signatory or "\r" in signatory:
        raise ValueError("Укажите подписанта одной строкой, от 3 до 150 символов.")
    target = await session.scalar(select(User).where(User.id == user_id).execution_options(populate_existing=True))
    event = await session.scalar(select(Event).where(Event.id == event_id).execution_options(populate_existing=True))
    reg = await session.scalar(select(EventRegistration).where(EventRegistration.user_id == user_id,
                                                             EventRegistration.event_id == event_id))
    if (not target or target.is_blocked or target.is_archived
            or target.application_status != ApplicationStatus.APPROVED
            or not event or not reg or reg.status not in allowed_statuses):
        raise ValueError("Выдача доступна только одобренному участнику с подтверждённым посещением.")
    return dict(full_name=(reg.signup or {}).get("full_name") or f"{target.first_name} {target.last_name or ''}".strip(),
                event_title=event.title, event_date=event.event_date.isoformat(),
                signatory=signatory, template_version=TEMPLATE_VERSION)


def snapshot_hash(snapshot):
    return hashlib.sha256(json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


async def issue_certificate(session, actor, settings, *, user_id, event_id, signatory, request_key, expected_hash):
    await require_issuer(session, actor, settings)
    if not request_key or len(request_key) > 64:
        raise ValueError("invalid_certificate_request")
    basis = f"event:{event_id}:user:{user_id}"
    await _lock(session, basis)
    existing_request = await session.scalar(select(CertificateIssue).where(CertificateIssue.request_key == request_key))
    if existing_request:
        if existing_request.basis_key != basis or snapshot_hash(existing_request.snapshot) != expected_hash:
            raise ValueError("certificate_request_conflict")
        return existing_request
    snapshot = await certificate_snapshot(session, user_id, event_id, signatory)
    if snapshot_hash(snapshot) != expected_hash:
        raise ValueError("Данные изменились. Подготовьте новый предпросмотр.")
    previous = await session.scalar(select(CertificateIssue).where(CertificateIssue.basis_key == basis)
                                    .order_by(CertificateIssue.revision.desc()).limit(1))
    if previous and previous.status == "issued":
        if previous.snapshot != snapshot:
            raise ValueError("Сертификат уже выдан. Перед исправлением отзовите прежний документ.")
        return previous
    now = datetime.now(timezone.utc)
    item = PortfolioItem(user_id=user_id, title=f"Участие: {snapshot['event_title']}", item_type="certificate",
                         description="Подтверждённое участие в мероприятии ЭРА", related_event_id=event_id,
                         issued_by=actor.id, verified_by=actor.id, status="verified", issued_at=now.date())
    session.add(item)
    await session.flush()
    issue = CertificateIssue(user_id=user_id, event_id=event_id, portfolio_item_id=item.id,
                             basis_key=basis, revision=previous.revision + 1 if previous else 1,
                             request_key=request_key, snapshot=snapshot, issued_by=actor.id, issued_at=now,
                             status="issued")
    session.add(issue)
    await session.flush()
    item.description = f"{issue.document_number}. Подтверждённое участие в мероприятии ЭРА."
    await audit(session, actor_id=actor.id, action="certificate.issued", entity_type="certificate", entity_id=issue.id,
                new_value={"number": issue.document_number, "revision": issue.revision, "template": TEMPLATE_VERSION})
    return issue


async def auto_issue_participation_certificate(session, actor, *, user_id: int, event_id: int):
    """Issue participation certificate right after attendance proof approval.

    Idempotent per event+user. Uses the baked seal/signature PDF template.
    Actor must already be a privileged admin (caller is proof reviewer).
    """
    basis = f"event:{event_id}:user:{user_id}"
    await _lock(session, basis)
    issued = await session.scalar(
        select(CertificateIssue)
        .where(CertificateIssue.basis_key == basis, CertificateIssue.status == "issued")
        .order_by(CertificateIssue.revision.desc())
        .limit(1)
    )
    if issued:
        return issued
    latest = await session.scalar(
        select(CertificateIssue)
        .where(CertificateIssue.basis_key == basis)
        .order_by(CertificateIssue.revision.desc())
        .limit(1)
    )
    snapshot = await certificate_snapshot(
        session, user_id, event_id, DEFAULT_PARTICIPATION_SIGNATORY
    )
    now = datetime.now(timezone.utc)
    request_key = f"auto-proof:{event_id}:{user_id}:{ (latest.revision + 1) if latest else 1 }"[:64]
    existing_request = await session.scalar(
        select(CertificateIssue).where(CertificateIssue.request_key == request_key)
    )
    if existing_request:
        return existing_request
    item = PortfolioItem(
        user_id=user_id,
        title=f"Сертификат участника: {snapshot['event_title']}",
        item_type="certificate",
        description="Автоматически выдан после подтверждения участия",
        related_event_id=event_id,
        issued_by=actor.id,
        verified_by=actor.id,
        status="verified",
        issued_at=now.date(),
    )
    session.add(item)
    await session.flush()
    issue = CertificateIssue(
        user_id=user_id,
        event_id=event_id,
        portfolio_item_id=item.id,
        basis_key=basis,
        revision=latest.revision + 1 if latest else 1,
        request_key=request_key,
        snapshot=snapshot,
        issued_by=actor.id,
        issued_at=now,
        status="issued",
    )
    session.add(issue)
    await session.flush()
    item.description = f"{issue.document_number}. Сертификат участника ЭРА."
    await audit(
        session,
        actor_id=actor.id,
        action="certificate.auto_issued",
        entity_type="certificate",
        entity_id=issue.id,
        new_value={"number": issue.document_number, "template": TEMPLATE_VERSION},
    )
    return issue


DELIVERY_STATES = ("pending", "sent", "needs_attention", "skipped")
# Explicit owner confirmation after the event is the basis here, so a participant
# whose attendance was never marked can still be chosen. Waitlist and cancelled
# registrations never qualify.
POST_EVENT_STATUSES = (RegistrationStatus.REGISTERED, RegistrationStatus.WILL_COME,
                       RegistrationStatus.ATTENDED, RegistrationStatus.NO_SHOW)


def delivery_keys(issue_id):
    return [f"event-certificate:{state}:{issue_id}" for state in DELIVERY_STATES]


async def enqueue_certificate_delivery(session, issue_id) -> bool:
    """Queue one Telegram delivery per certificate, whatever its earlier outcome was."""
    from app.database.models import AppSetting

    if await session.scalar(select(AppSetting.id).where(AppSetting.key.in_(delivery_keys(issue_id))).limit(1)):
        return False
    session.add(AppSetting(key=f"event-certificate:pending:{issue_id}", value={"issue_id": issue_id}))
    return True


async def issue_post_event_certificate(session, actor, *, user_id: int, event_id: int, automatic: bool = False):
    """Issue after an event; returns ``(issue, created)``.

    By default the owner's explicit choice is the basis. ``automatic`` issues
    without one and therefore accepts only confirmed attendance.

    Any earlier document for the same event and person wins, including a revoked
    one: a revocation is a human decision that a batch must not silently undo.
    """
    basis = f"event:{event_id}:user:{user_id}"
    await _lock(session, basis)
    latest = await session.scalar(
        select(CertificateIssue).where(CertificateIssue.basis_key == basis)
        .order_by(CertificateIssue.revision.desc()).limit(1)
    )
    if latest is not None:
        return latest, False
    snapshot = await certificate_snapshot(session, user_id, event_id, DEFAULT_PARTICIPATION_SIGNATORY,
                                          allowed_statuses=((RegistrationStatus.ATTENDED,) if automatic
                                                            else POST_EVENT_STATUSES))
    now = datetime.now(timezone.utc)
    item = PortfolioItem(user_id=user_id, title=f"Сертификат участника: {snapshot['event_title']}",
                         item_type="certificate", description=("Выдан автоматически после подтверждённого посещения" if automatic
                                      else "Выдан организатором после мероприятия"),
                         related_event_id=event_id, issued_by=actor.id, verified_by=actor.id,
                         status="verified", issued_at=now.date())
    session.add(item)
    await session.flush()
    issue = CertificateIssue(user_id=user_id, event_id=event_id, portfolio_item_id=item.id, basis_key=basis,
                             revision=1, request_key=f"post-event:{event_id}:{user_id}"[:64], snapshot=snapshot,
                             issued_by=actor.id, issued_at=now, status="issued")
    session.add(issue)
    await session.flush()
    item.description = f"{issue.document_number}. Сертификат участника ЭРА."
    await audit(session, actor_id=actor.id, action="certificate.post_event_issued", entity_type="certificate",
                entity_id=issue.id, new_value={"number": issue.document_number, "template": TEMPLATE_VERSION,
                                               "automatic": automatic})
    await enqueue_certificate_delivery(session, issue.id)
    return issue, True


async def revoke_certificate(session, actor, settings, issue_id, reason):

    await require_issuer(session, actor, settings)
    if not reason or not 3 <= len(reason.strip()) <= 1000:
        raise ValueError("Укажите причину отзыва от 3 до 1000 символов.")
    issue = await session.get(CertificateIssue, issue_id)
    if issue is None:
        raise ValueError("Сертификат не найден.")
    await _lock(session, issue.basis_key)
    issue = await session.scalar(select(CertificateIssue).where(CertificateIssue.id == issue_id)
                                 .with_for_update().execution_options(populate_existing=True))
    if issue.status == "revoked":
        return issue
    issue.status, issue.revoked_by = "revoked", actor.id
    issue.revoked_at, issue.revocation_reason = datetime.now(timezone.utc), reason.strip()
    item = await session.get(PortfolioItem, issue.portfolio_item_id)
    item.status = "revoked"
    await audit(session, actor_id=actor.id, action="certificate.revoked", entity_type="certificate", entity_id=issue.id,
                new_value={"reason": reason.strip()})
    return issue


# Rendering one PDF briefly takes about 110 MB of a 512 MB server, so a whole
# event's certificates go out one at a time, with a pause, over several runs.
DELIVERIES_PER_RUN = 5
DELIVERY_PAUSE_SECONDS = 3


async def deliver_requested_certificates(bot, settings, session_factory):
    from aiogram.types import BufferedInputFile
    from app.database.models import AppSetting
    from app.services.certificate_pdf_service import build_certificate_pdf
    from app.services.notification_service import safe_send_once

    await backfill_points_certificates(session_factory)
    async with session_factory() as session:
        rows = list(await session.scalars(select(AppSetting).where(
            AppSetting.key.like("event-certificate:pending:%"),
        ).order_by(AppSetting.id).limit(DELIVERIES_PER_RUN).with_for_update(skip_locked=True)))
        for index, row in enumerate(rows):
            if index:
                await asyncio.sleep(DELIVERY_PAUSE_SECONDS)
            issue = await session.get(CertificateIssue, row.value["issue_id"])
            user = await session.get(User, issue.user_id) if issue else None
            status = "skipped"
            if issue and issue.status == "issued" and user and not user.is_archived and not user.is_blocked:
                # Rendering is CPU-bound: a batch must not stall the bot and /ready.
                pdf = await asyncio.to_thread(build_certificate_pdf, issue.snapshot,
                                              number=issue.document_number, issued_at=issue.issued_at)
                result = await safe_send_once(bot, settings, user.telegram_id, "Ваш сертификат участника ЭРА",
                    delivery_key=f"event-certificate:{issue.id}", notification_type="event_certificate",
                    document=BufferedInputFile(pdf, filename=f"{issue.document_number}.pdf"), max_attempts=1)
                status = "sent" if result.sent else "needs_attention"
            row.key = row.key.replace(":pending:", f":{status}:")
        await session.commit()


POINTS_CERTIFICATE_THRESHOLD = 1000
POINTS_CERTIFICATE_PHRASE = "за активное участие в жизни сообщества"


async def issue_points_certificate(session, user_id: int):
    """Issue the one automatic «Участник ЭРА» certificate at 1000 points.

    Owner decision 2026-12: points unlock only this first certificate. Once per
    person, ever (a revoked one is not re-issued). Returns the new issue or None.
    """
    from app.services.points_service import total_points

    basis = f"points:{POINTS_CERTIFICATE_THRESHOLD}:user:{user_id}"
    await _lock(session, basis)
    if await session.scalar(select(CertificateIssue.id).where(CertificateIssue.basis_key == basis).limit(1)):
        return None
    target = await session.get(User, user_id)
    if (not target or target.is_blocked or target.is_archived
            or target.application_status != ApplicationStatus.APPROVED):
        return None
    if await total_points(session, user_id) < POINTS_CERTIFICATE_THRESHOLD:
        return None
    now = datetime.now(timezone.utc)
    snapshot = dict(full_name=f"{target.first_name} {target.last_name or ''}".strip(),
                    event_title="Молодёжное сообщество ЭРА", event_date=now.date().isoformat(),
                    phrase=POINTS_CERTIFICATE_PHRASE, title=f"«Участник ЭРА» за {POINTS_CERTIFICATE_THRESHOLD} баллов", signatory=DEFAULT_PARTICIPATION_SIGNATORY,
                    template_version=TEMPLATE_VERSION, basis="points")
    item = PortfolioItem(user_id=user_id, title="Сертификат «Участник ЭРА»", item_type="certificate",
                         description=f"Выдан автоматически за {POINTS_CERTIFICATE_THRESHOLD} баллов",
                         issued_by=user_id, verified_by=user_id, status="verified", issued_at=now.date())
    session.add(item)
    await session.flush()
    issue = CertificateIssue(user_id=user_id, event_id=None, portfolio_item_id=item.id, basis_key=basis,
                             revision=1, request_key=f"points-cert:{user_id}"[:64], snapshot=snapshot,
                             issued_by=user_id, issued_at=now, status="issued")
    session.add(issue)
    await session.flush()
    item.description = f"{issue.document_number}. Сертификат «Участник ЭРА» за {POINTS_CERTIFICATE_THRESHOLD} баллов."
    await audit(session, actor_id=None, action="certificate.points_issued", entity_type="certificate",
                entity_id=issue.id, new_value={"number": issue.document_number, "template": TEMPLATE_VERSION})
    await enqueue_certificate_delivery(session, issue.id)
    return issue


POINTS_BACKFILL_KEY = "points-cert:backfill:v1"


async def backfill_points_certificates(session_factory) -> int:
    """Once ever: issue «Участник ЭРА» to everyone already at 1000+ points.

    Owner approved 2026-12-22. The unique AppSetting key is the once-only
    guard; delivery then goes through the normal queue, a few per minute.
    """
    from sqlalchemy import func
    from sqlalchemy.exc import IntegrityError

    from app.database.models import AppSetting, PointTransaction

    async with session_factory() as session:
        if await session.scalar(select(AppSetting.id).where(AppSetting.key == POINTS_BACKFILL_KEY)):
            return 0
        try:
            async with session.begin_nested():
                session.add(AppSetting(key=POINTS_BACKFILL_KEY, value={"started": True}))
                await session.flush()
        except IntegrityError:
            return 0
        user_ids = list(await session.scalars(
            select(PointTransaction.user_id).group_by(PointTransaction.user_id)
            .having(func.sum(PointTransaction.points) >= POINTS_CERTIFICATE_THRESHOLD)
        ))
        issued = 0
        for user_id in user_ids:
            async with session.begin_nested():
                if await issue_points_certificate(session, user_id):
                    issued += 1
        marker = await session.scalar(select(AppSetting).where(AppSetting.key == POINTS_BACKFILL_KEY))
        marker.value = {"issued": issued, "candidates": len(user_ids)}
        await session.commit()
        return issued
