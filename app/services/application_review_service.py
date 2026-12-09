from __future__ import annotations

from dataclasses import dataclass

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AppSetting, AuditLog, User
from app.services.audit_service import audit
from app.services.digital_engagement_service import award_profile_completion
from app.services.points_service import add_points
from app.services.referral_service import award_registration_referral
from app.utils import texts
from app.utils.constants import ApplicationStatus, ParticipationStatus, Role


@dataclass(frozen=True)
class ApplicationDecision:
    changed: bool
    code: str
    old_status: str | None
    new_status: str | None


APPLICATION_REVIEW_ACTIONS = ('user.registered', 'user.resubmitted', 'user.approved', 'user.rejected', 'user.needs_info')


def resolved_general_chat_url(settings) -> str | None:
    """Prefer runtime/general_chat_url setting (bind + /setsetting), never invent a new link."""
    url = str(getattr(settings, "general_chat_url", "") or "").strip()
    return url or None


def general_chat_invite_markup(url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Общий чат ЭРА", url=url)]]
    )


_INVITE_TRANSIENT_ERRORS = frozenset({
    "telegram_retry_after",
    "delivery_ledger_unavailable",
    "delivery_in_flight",
    "delivery_retry_ledger_failed",
})


def invite_needs_retry(result, *, attempts: int, max_attempts: int = 3) -> bool:
    """Retain intent only for definite transient invite failures (not uncertain)."""
    if result is None:
        return False
    if result.status != "failed":
        return False
    if result.error_code not in _INVITE_TRANSIENT_ERRORS:
        return False
    return attempts < max_attempts


async def send_approval_general_chat_invite(
    bot,
    settings,
    telegram_id: int,
    *,
    user_id: int,
    revision: int | None = None,
):
    """DM the configured general-chat invite after a positive registration answer.

    Uses the existing ``general_chat_url`` setting (default env / AppSetting override).
    Idempotent via ``safe_send_once`` so retries do not spam.
    Returns the delivery result, or ``None`` when no URL is configured.
    """
    url = resolved_general_chat_url(settings)
    if not url:
        return None
    from app.services.notification_service import safe_send_once

    key = f"application-general-chat:{user_id}:{int(revision or 0)}"
    return await safe_send_once(
        bot,
        settings,
        telegram_id,
        texts.application_general_chat_invite(url),
        delivery_key=key,
        notification_type="application_general_chat",
        parse_mode=None,
        reply_markup=general_chat_invite_markup(url),
    )


async def application_review_version(session: AsyncSession, user_id: int) -> int:
    await session.flush()
    return int(await session.scalar(select(func.max(AuditLog.id)).where(
        AuditLog.entity_type == 'user', AuditLog.entity_id == user_id,
        AuditLog.action.in_(APPLICATION_REVIEW_ACTIONS))) or 0)


async def stage_application_notice(session: AsyncSession, target: User, *, text: str) -> str:
    """Same-transaction pending intent; Telegram uses the shared delivery ledger."""
    import json
    revision = await application_review_version(session, target.id)
    key = f'application-notice:{target.id}:{revision}'
    row = await session.scalar(select(AppSetting).where(AppSetting.key == key))
    if row is None:
        session.add(AppSetting(key=key, value=json.dumps({
            'user_id': target.id, 'telegram_id': target.telegram_id,
            'status': target.application_status, 'text': text,
        }, ensure_ascii=False)))
    return key


async def deliver_application_notices(bot, settings, session_factory, *, only_key: str | None = None) -> None:
    """Retry definite failures; uncertain deliveries remain for operator review."""
    import json
    from app.keyboards.participant import main_inline_keyboard
    from app.services.chat_access_service import sync_user_chat_access
    from app.services.notification_service import safe_send_once
    async with session_factory() as session:
        query = select(AppSetting.key).where(AppSetting.key.like('application-notice:%')).order_by(AppSetting.key).limit(50)
        if only_key:
            query = select(AppSetting.key).where(AppSetting.key == only_key)
        keys = list((await session.scalars(query)).all())
    for key in keys:
        async with session_factory() as session:
            row = await session.scalar(select(AppSetting).where(AppSetting.key == key).with_for_update())
            if row is None:
                continue
            payload = json.loads(row.value) if isinstance(row.value, str) else row.value
            target = await session.scalar(select(User).where(User.id == payload['user_id']).with_for_update())
            if (not target or target.is_archived or target.is_blocked
                or target.telegram_id != payload['telegram_id'] or target.application_status != payload['status']
                or await application_review_version(session, target.id) != int(key.rsplit(':', 1)[-1])):
                await session.delete(row)
                await session.commit()
                continue
            decision_done = bool(payload.get('decision_done'))
            if not decision_done:
                if payload['status'] in {ApplicationStatus.APPROVED, ApplicationStatus.REJECTED}:
                    attempts = int(payload.get('access_attempts', 0))
                    if attempts < 3:
                        _, failed = await sync_user_chat_access(bot, settings, session, target)
                        payload['access_attempts'] = attempts + 1
                        row.value = json.dumps(payload, ensure_ascii=False)
                        if failed and attempts + 1 < 3:
                            # The committed decision survives transport failure. The
                            # same notice worker resumes access synchronization.
                            await session.commit()
                            continue
                markup = None
                if payload['status'] == ApplicationStatus.APPROVED:
                    from app.services.event_entry_service import with_pending_event_button
                    markup = await with_pending_event_button(
                        session, target.telegram_id,
                        main_inline_keyboard(miniapp_url=settings.effective_miniapp_url))
                result = await safe_send_once(bot, settings, target.telegram_id, payload['text'],
                    delivery_key=key, notification_type='application_decision', parse_mode=None,
                    reply_markup=markup)
                permanent_failure = result.status == 'failed' and (
                    result.error_code not in {
                        'telegram_retry_after', 'delivery_ledger_unavailable',
                        'delivery_in_flight', 'delivery_retry_ledger_failed',
                    }
                    or result.attempt_count >= 3)
                terminal = permanent_failure or result.status in {
                    'sent', 'blocked', 'unreachable', 'uncertain', 'skipped',
                }
                if not terminal:
                    continue
                payload['decision_done'] = True
                row.value = json.dumps(payload, ensure_ascii=False)

            if payload['status'] == ApplicationStatus.APPROVED:
                # Separate idempotent DM; retain this intent only for definite
                # transient invite failures (never retry uncertain receipts).
                revision = int(key.rsplit(':', 1)[-1])
                invite_attempts = int(payload.get('invite_attempts', 0))
                invite_result = await send_approval_general_chat_invite(
                    bot, settings, target.telegram_id, user_id=target.id, revision=revision,
                )
                if invite_needs_retry(invite_result, attempts=invite_attempts + 1):
                    payload['invite_attempts'] = invite_attempts + 1
                    payload['decision_done'] = True
                    row.value = json.dumps(payload, ensure_ascii=False)
                    await session.commit()
                    continue

            await session.delete(row)
            await session.commit()


async def approve_application(
    session: AsyncSession,
    target: User,
    *,
    actor_id: int | None,
) -> ApplicationDecision:
    await session.flush()
    await session.refresh(target, attribute_names=['application_status'], with_for_update=True)
    if target.application_status == ApplicationStatus.APPROVED:
        return ApplicationDecision(False, "already_approved", target.application_status, target.application_status)
    if target.application_status == ApplicationStatus.REJECTED:
        return ApplicationDecision(False, "already_rejected", target.application_status, target.application_status)

    old = target.application_status
    target.application_status = ApplicationStatus.APPROVED
    target.role = Role.PARTICIPANT
    target.participation_status = ParticipationStatus.NEW_MEMBER
    await add_points(
        session,
        user_id=target.id,
        points=100,
        reason="Регистрация в боте",
        approved_by=actor_id,
        source_type="registration_approval",
        source_id=target.id,
        idempotency_key=f"registration_approval:{target.id}",
    )
    # Registration requires the full participant profile. Award the approved
    # profile-completion rule only when the persisted User fields really
    # satisfy the completeness check; idempotency prevents re-approval/retry
    # from paying twice and the global monthly digital cap still applies.
    await award_profile_completion(session, target, profile_version="v1")

    # Referral stage 1 is tied to the authoritative application decision.
    # Opening/joining a chat must never produce referral points. The referral
    # service remains idempotent, so retries or repeated approval handlers
    # cannot pay this stage twice.
    await award_registration_referral(session, invitee_user_id=target.id)

    await audit(
        session,
        actor_id=actor_id,
        action="user.approved",
        entity_type="user",
        entity_id=target.id,
        old_value={"application_status": old},
        new_value={"application_status": target.application_status},
    )
    return ApplicationDecision(True, "approved", old, target.application_status)


async def reject_application(
    session: AsyncSession,
    target: User,
    *,
    actor_id: int | None,
    comment: str,
) -> ApplicationDecision:
    await session.flush()
    await session.refresh(target, attribute_names=['application_status'], with_for_update=True)
    if target.application_status == ApplicationStatus.APPROVED:
        return ApplicationDecision(False, "already_approved", target.application_status, target.application_status)
    if target.application_status == ApplicationStatus.REJECTED:
        return ApplicationDecision(False, "already_rejected", target.application_status, target.application_status)

    old = target.application_status
    target.application_status = ApplicationStatus.REJECTED
    await audit(
        session,
        actor_id=actor_id,
        action="user.rejected",
        entity_type="user",
        entity_id=target.id,
        old_value={"application_status": old},
        new_value={"application_status": target.application_status, "comment": comment},
    )
    return ApplicationDecision(True, "rejected", old, target.application_status)


async def request_more_info(
    session: AsyncSession,
    target: User,
    *,
    actor_id: int | None,
    comment: str,
) -> ApplicationDecision:
    await session.flush()
    await session.refresh(target, attribute_names=['application_status'], with_for_update=True)
    if target.application_status == ApplicationStatus.APPROVED:
        return ApplicationDecision(False, "already_approved", target.application_status, target.application_status)
    if target.application_status == ApplicationStatus.REJECTED:
        return ApplicationDecision(False, "already_rejected", target.application_status, target.application_status)

    old = target.application_status
    target.application_status = ApplicationStatus.NEEDS_INFO
    await audit(
        session,
        actor_id=actor_id,
        action="user.needs_info",
        entity_type="user",
        entity_id=target.id,
        old_value={"application_status": old},
        new_value={"application_status": target.application_status, "comment": comment},
    )
    return ApplicationDecision(True, "needs_info", old, target.application_status)
