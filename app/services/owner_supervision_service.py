"""Owner oversight of supervised administrators.

Some full admins (OWNER_SUPERVISED_ADMIN_TELEGRAM_IDS) act immediately, but
the owner gets a private notice about each of their audited actions and can
roll back a mistake. AuditLog is already the complete record of mutating
actions, so this only reads it after commit; nothing in the admin flows
changes. Off while the list is empty.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import AppSetting, AuditLog, User
from app.services.admin_activity_feed_service import ACTION_LABELS, _humanize_fallback
from app.services.notification_service import safe_send_once

logger = logging.getLogger(__name__)

CURSOR_KEY = "owner_supervision:audit_cursor"
NOTICE_TYPE = "owner_supervised_admin_action"
BATCH_LIMIT = 50
# Sequence order is not commit order: a lower-id audit row may still be in
# flight. Rows younger than this are left for the next run so the cursor never
# jumps past an uncommitted action.
COMMIT_GRACE = timedelta(minutes=2)


async def _owner_chat(session: AsyncSession, settings: Settings, supervised: set[int]) -> int | None:
    explicit = settings.event_registration_owner_telegram_id
    owner: User | None = None
    if explicit:
        owner = await session.scalar(select(User).where(User.telegram_id == explicit))
    elif settings.era_chair_user_id:
        owner = await session.get(User, settings.era_chair_user_id)
    if owner is None or owner.is_blocked or owner.is_archived or not owner.telegram_id:
        return None
    if int(owner.telegram_id) in supervised:
        return None
    return int(owner.telegram_id)


def format_notice(log: AuditLog, actor: User, timezone: str) -> str:
    name = " ".join(part for part in (actor.first_name, actor.last_name) if part) or str(actor.telegram_id)
    summary = ACTION_LABELS.get(log.action, _humanize_fallback(log.action))
    created = log.created_at
    when = created.astimezone(ZoneInfo(timezone)).strftime("%d.%m %H:%M") if created else ""
    obj = f"{log.entity_type} #{log.entity_id}" if log.entity_id is not None else log.entity_type
    return (
        "👁 Действие администратора\n\n"
        f"{name} {summary}\n"
        f"Объект: {obj}\n"
        f"Время: {when}\n\n"
        "Если что-то нужно отменить, это можно сделать в админ-панели."
    )


async def deliver_supervised_admin_notices(bot: Bot, settings: Settings, session_factory) -> int:
    supervised = {int(value) for value in settings.owner_supervised_admin_telegram_ids or []}
    if not supervised:
        return 0
    async with session_factory() as session:
        cursor_row = await session.scalar(select(AppSetting).where(AppSetting.key == CURSOR_KEY))
        if cursor_row is None:
            # First run: start from now, never replay history.
            latest = await session.scalar(select(func.max(AuditLog.id))) or 0
            session.add(AppSetting(key=CURSOR_KEY, value={"last_id": int(latest)}))
            await session.commit()
            return 0
        last_id = int((cursor_row.value or {}).get("last_id", 0))
        owner_chat = await _owner_chat(session, settings, supervised)
        if owner_chat is None:
            logger.warning("Supervised admin notices skipped: owner account is not configured or inactive")
            return 0
        rows = (
            await session.execute(
                select(AuditLog, User)
                .join(User, User.id == AuditLog.actor_id)
                .where(AuditLog.id > last_id, AuditLog.created_at <= datetime.now().astimezone() - COMMIT_GRACE)
                .order_by(AuditLog.id)
                .limit(BATCH_LIMIT)
            )
        ).all()
        batch_end = last_id
        candidates: list[tuple[AuditLog, User]] = []
        for log, actor in rows:
            batch_end = log.id
            if actor.telegram_id is not None and int(actor.telegram_id) in supervised:
                candidates.append((log, actor))
        notices = [(log.id, format_notice(log, actor, settings.timezone)) for log, actor in candidates]

    sent = 0
    advanced_to = batch_end
    for log_id, text in notices:
        result = await safe_send_once(
            bot, settings, owner_chat, text,
            # The text includes a mutable display name; keying on its hash keeps a
            # retry after a rename from being rejected as a payload conflict.
            delivery_key=f"owner-supervision:audit:{log_id}:{owner_chat}:"
                         + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
            notification_type=NOTICE_TYPE,
        )
        if result.status == "failed" and not result.duplicate:
            # Retryable failure: start from this row next run. Uncertain
            # deliveries are never retried (the ledger keeps them).
            advanced_to = log_id - 1
            break
        sent += int(result.sent)

    if advanced_to != last_id:
        async with session_factory() as session:
            row = await session.scalar(select(AppSetting).where(AppSetting.key == CURSOR_KEY))
            if row is not None:
                row.value = {"last_id": int(advanced_to), "updated_at": datetime.now().astimezone().isoformat()}
                await session.commit()
    return sent
