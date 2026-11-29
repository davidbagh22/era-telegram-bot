"""Delivery metrics for admin broadcast campaigns, read from the producer's ledger keys."""
from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Broadcast
from app.database.system_models import NotificationDelivery

ERROR_STATUSES = ("failed", "blocked", "unreachable", "uncertain", "conflict")


def _receipt_filter(campaign_id: int):
    return or_(
        NotificationDelivery.delivery_key.like(f"admin-campaign:{campaign_id}:user:%"),
        NotificationDelivery.delivery_key == f"admin-campaign:{campaign_id}:group",
        NotificationDelivery.delivery_key.like(f"general-topic:%:broadcast:{campaign_id}"),
    )


def campaign_audience(item: Broadcast) -> int:
    meta = item.audience_filter_json or {}
    ids = meta.get("recipient_ids")
    count = len(ids) if isinstance(ids, list) else 0
    if item.audience_type == "leaders" and meta.get("mode") in {"group", "both"}:
        count += 1
    return count


async def campaign_delivery_counts(session: AsyncSession, campaign_id: int) -> tuple[int, int]:
    rows = (
        await session.execute(
            select(NotificationDelivery.status, func.count(NotificationDelivery.id))
            .where(_receipt_filter(campaign_id))
            .group_by(NotificationDelivery.status)
        )
    ).all()
    sent = sum(int(n) for status, n in rows if status == "sent")
    errors = sum(int(n) for status, n in rows if status in ERROR_STATUSES)
    return sent, errors
