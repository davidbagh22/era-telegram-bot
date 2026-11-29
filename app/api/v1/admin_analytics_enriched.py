"""Enriched 4-block Admin Analytics API (Section 5).

Keeps all existing analytics endpoints untouched and adds structured period
metrics (7d default / 30d / custom in Asia/Yerevan), previous-period
comparisons, numerator/denominator ratios, zero vs no-data vs incomplete-period
distinction, and paginated drilldown rows.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session, get_settings
from app.api.v1.admin_executive_export import require_admin
from app.config import Settings
from app.database.leadership_models import BroadcastAcknowledgement
from app.database.models import (
    AuditLog,
    Broadcast,
    Direction,
    Event,
    EventRegistration,
    PointTransaction,
    Task,
    TaskDelivery,
    TaskParticipant,
    TaskSubmission,
    User,
)
from app.database.system_models import NotificationDelivery
from app.services.leaders_workspace import TERMINAL, meta as task_meta
from app.utils.constants import ApplicationStatus, EventStatus, RegistrationStatus, TaskStatus

router = APIRouter(prefix="/admin/analytics/blocks", tags=["admin-analytics-enriched"])
YEREVAN = ZoneInfo("Asia/Yerevan")
BlockKey = Literal["community", "events", "tasks_leaders", "broadcasts"]


def _resolve_window(
    period: Literal["7d", "30d", "custom"],
    start_date: date | None,
    end_date: date | None,
    tz_name: str,
    now_utc: datetime | None = None,
) -> tuple[datetime, datetime, datetime, datetime, date, date, bool]:
    zone = ZoneInfo(tz_name or "Asia/Yerevan")
    now_local = (now_utc or datetime.now(timezone.utc)).astimezone(zone)
    today = now_local.date()
    if period == "custom":
        if start_date is None or end_date is None:
            raise ValueError("Укажите дату начала и окончания периода.")
        if end_date < start_date:
            raise ValueError("Дата окончания не может быть раньше даты начала.")
        if (end_date - start_date).days > 366:
            raise ValueError("Период не должен превышать 366 дней.")
        d_start, d_end = start_date, end_date
    else:
        days = 7 if period == "7d" else 30
        d_end = today
        d_start = today - timedelta(days=days - 1)

    start_local = datetime.combine(d_start, time.min, tzinfo=zone)
    end_local_full = datetime.combine(d_end + timedelta(days=1), time.min, tzinfo=zone)
    incomplete_period = d_end >= today
    end_local_effective = min(end_local_full, now_local) if incomplete_period else end_local_full

    span_days = (d_end - d_start).days + 1
    prev_end_date = d_start - timedelta(days=1)
    prev_start_date = prev_end_date - timedelta(days=span_days - 1)
    prev_start = datetime.combine(prev_start_date, time.min, tzinfo=zone).astimezone(timezone.utc)
    prev_end = datetime.combine(d_start, time.min, tzinfo=zone).astimezone(timezone.utc)

    return (
        start_local.astimezone(timezone.utc),
        end_local_effective.astimezone(timezone.utc),
        prev_start,
        prev_end,
        d_start,
        d_end,
        incomplete_period,
    )


def _ratio(numerator: int, denominator: int) -> dict[str, Any]:
    if denominator <= 0:
        return {"numerator": numerator, "denominator": denominator, "percent": None, "status": "no_data"}
    return {
        "numerator": numerator,
        "denominator": denominator,
        "percent": round((numerator / denominator) * 100, 1),
        "status": "ok",
    }


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


async def _community_metrics(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    prev_start: datetime,
    prev_end: datetime,
    d_start: date,
    d_end: date,
    tz_name: str,
) -> dict[str, Any]:
    zone = ZoneInfo(tz_name or "Asia/Yerevan")
    approved_users = list(
        (
            await session.scalars(
                select(User).where(
                    User.application_status == ApplicationStatus.APPROVED,
                    User.is_archived.is_(False),
                    User.is_blocked.is_(False),
                )
            )
        ).all()
    )
    bot_starts = int(
        await session.scalar(
            select(func.count(User.id)).where(User.created_at >= start, User.created_at < end)
        )
        or 0
    )
    prev_bot_starts = int(
        await session.scalar(
            select(func.count(User.id)).where(User.created_at >= prev_start, User.created_at < prev_end)
        )
        or 0
    )

    # Confirmed joins via AuditLog first approval or fallback to user.created_at when approved.
    approval_logs = (
        await session.execute(
            select(AuditLog.entity_id, func.min(AuditLog.created_at))
            .where(AuditLog.entity_type == "user", AuditLog.action == "application.approved")
            .group_by(AuditLog.entity_id)
        )
    ).all()
    approved_at_by_user = {uid: _utc(ts) for uid, ts in approval_logs if uid and ts}
    for u in approved_users:
        if u.id not in approved_at_by_user and u.created_at:
            approved_at_by_user[u.id] = _utc(u.created_at)

    joins_cur = [uid for uid, ts in approved_at_by_user.items() if ts and start <= ts < end]
    joins_prev = [uid for uid, ts in approved_at_by_user.items() if ts and prev_start <= ts < prev_end]

    # Active users in window: >=1 positive PointTransaction, EventRegistration, or TaskSubmission.
    async def _active_set(w_start: datetime, w_end: datetime) -> set[int]:
        pts = set((await session.scalars(
            select(PointTransaction.user_id).where(PointTransaction.created_at >= w_start, PointTransaction.created_at < w_end)
        )).all())
        regs = set((await session.scalars(
            select(EventRegistration.user_id).where(EventRegistration.created_at >= w_start, EventRegistration.created_at < w_end)
        )).all())
        subs = set((await session.scalars(
            select(TaskSubmission.user_id).where(TaskSubmission.created_at >= w_start, TaskSubmission.created_at < w_end)
        )).all())
        return {uid for uid in (pts | regs | subs) if uid}

    active_cur = await _active_set(start, end)
    active_prev = await _active_set(prev_start, prev_end)
    prior_ever = await _active_set(datetime(2020, 1, 1, tzinfo=timezone.utc), start)
    first_time_active = len(active_cur - prior_ever)
    repeat_active = len(active_cur & prior_ever)

    # Newcomers first task within 14d (full 14-day observation window required).
    now_utc = datetime.now(timezone.utc)
    eligible_newcomers = [
        uid for uid in joins_cur
        if approved_at_by_user.get(uid) and approved_at_by_user[uid] + timedelta(days=14) <= now_utc
    ]
    newcomers_with_task = 0
    if eligible_newcomers:
        part_rows = (
            await session.execute(
                select(TaskParticipant.user_id, func.min(TaskParticipant.created_at))
                .where(TaskParticipant.user_id.in_(eligible_newcomers))
                .group_by(TaskParticipant.user_id)
            )
        ).all()
        first_task_by_user = {uid: _utc(ts) for uid, ts in part_rows if uid and ts}
        for uid in eligible_newcomers:
            ft = first_task_by_user.get(uid)
            joined = approved_at_by_user[uid]
            if ft and joined and ft <= joined + timedelta(days=14):
                newcomers_with_task += 1

    # Daily trend for confirmed joins
    daily_counts: dict[str, int] = {}
    cursor = d_start
    while cursor <= d_end:
        daily_counts[cursor.isoformat()] = 0
        cursor += timedelta(days=1)
    for uid in joins_cur:
        ts = approved_at_by_user[uid]
        if ts:
            day_s = ts.astimezone(zone).date().isoformat()
            if day_s in daily_counts:
                daily_counts[day_s] += 1

    return {
        "definition": "Активный участник — хотя бы одно подтверждённое действие за период (запись на мероприятие, отправка задания или начисление баллов).",
        "confirmed_joins": len(joins_cur),
        "confirmed_joins_prev": len(joins_prev),
        "bot_starts": bot_starts,
        "bot_starts_prev": prev_bot_starts,
        "active_users": len(active_cur),
        "active_users_prev": len(active_prev),
        "first_time_active": first_time_active,
        "repeat_active": repeat_active,
        "newcomers_first_task_14d": _ratio(newcomers_with_task, len(eligible_newcomers)),
        "daily_joins": [{"date": k, "value": v} for k, v in daily_counts.items()],
    }


async def _events_metrics(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    prev_start: datetime,
    prev_end: datetime,
    d_start: date,
    d_end: date,
) -> dict[str, Any]:
    regs_cur = (
        await session.scalars(
            select(EventRegistration).where(EventRegistration.created_at >= start, EventRegistration.created_at < end)
        )
    ).all()
    regs_prev = int(
        await session.scalar(
            select(func.count(EventRegistration.id)).where(
                EventRegistration.created_at >= prev_start, EventRegistration.created_at < prev_end
            )
        )
        or 0
    )
    registrations_count = len(regs_cur)
    cancellations_count = sum(
        1 for r in regs_cur if r.status in {RegistrationStatus.CANCELLED, RegistrationStatus.NOT_COMING}
    )

    events_in_window = list(
        (
            await session.scalars(
                select(Event)
                .where(Event.event_date >= d_start, Event.event_date <= d_end)
                .order_by(Event.event_date.desc(), Event.id.desc())
            )
        ).all()
    )
    event_ids = [e.id for e in events_in_window]
    regs_by_event: dict[int, list[EventRegistration]] = {eid: [] for eid in event_ids}
    if event_ids:
        for r in (
            await session.scalars(select(EventRegistration).where(EventRegistration.event_id.in_(event_ids)))
        ).all():
            regs_by_event[r.event_id].append(r)

    completed_attended = 0
    completed_registered = 0
    breakdown = []
    for ev in events_in_window:
        ev_regs = regs_by_event[ev.id]
        active_r = sum(
            1
            for r in ev_regs
            if r.status in {RegistrationStatus.REGISTERED, RegistrationStatus.WILL_COME, RegistrationStatus.ATTENDED, RegistrationStatus.NO_SHOW}
        )
        attended_r = sum(1 for r in ev_regs if r.status == RegistrationStatus.ATTENDED)
        cancelled_r = sum(
            1 for r in ev_regs if r.status in {RegistrationStatus.CANCELLED, RegistrationStatus.NOT_COMING}
        )
        is_completed = ev.status in {EventStatus.COMPLETED, EventStatus.REPORT_SUBMITTED}
        if is_completed and active_r > 0:
            completed_attended += attended_r
            completed_registered += active_r
        breakdown.append({
            "event_id": ev.id,
            "title": ev.title,
            "event_date": ev.event_date.isoformat(),
            "status": str(ev.status),
            "registered": active_r,
            "cancelled": cancelled_r,
            "attended": attended_r,
            "attendance_rate": _ratio(attended_r, active_r) if is_completed else {"numerator": attended_r, "denominator": active_r, "percent": None, "status": "incomplete_period"},
        })

    return {
        "registrations": registrations_count,
        "registrations_prev": regs_prev,
        "cancellations": cancellations_count,
        "confirmed_attendances": completed_attended,
        "attendance_rate": _ratio(completed_attended, completed_registered),
        "events_count": len(events_in_window),
        "events": breakdown[:20],
    }


async def _tasks_leaders_metrics(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    prev_start: datetime,
    prev_end: datetime,
) -> dict[str, Any]:
    tasks_in_window = list(
        (
            await session.scalars(
                select(Task).where(Task.created_at >= start, Task.created_at < end).order_by(Task.id.desc())
            )
        ).all()
    )
    prev_issued = int(
        await session.scalar(
            select(func.count(Task.id)).where(Task.created_at >= prev_start, Task.created_at < prev_end)
        )
        or 0
    )
    all_active_tasks = list(
        (
            await session.scalars(
                select(Task).where(Task.status.notin_(list(TERMINAL)))
            )
        ).all()
    )
    task_ids = list({t.id for t in tasks_in_window} | {t.id for t in all_active_tasks})
    leaders_task_ids = set(
        (
            await session.scalars(
                select(TaskDelivery.task_id).where(
                    TaskDelivery.chat_key == "leaders",
                    TaskDelivery.task_id.in_(task_ids) if task_ids else False,
                )
            )
        ).all()
    ) if task_ids else set()

    participants = list(
        (
            await session.scalars(
                select(TaskParticipant).where(TaskParticipant.task_id.in_(task_ids))
            )
        ).all()
    ) if task_ids else []
    submissions = list(
        (
            await session.scalars(
                select(TaskSubmission).where(TaskSubmission.task_id.in_(task_ids)).order_by(TaskSubmission.id.asc())
            )
        ).all()
    ) if task_ids else []

    parts_by_task: dict[int, list[TaskParticipant]] = {}
    for p in participants:
        parts_by_task.setdefault(p.task_id, []).append(p)
    subs_by_task: dict[int, list[TaskSubmission]] = {}
    for s in submissions:
        subs_by_task.setdefault(s.task_id, []).append(s)

    issued = len(tasks_in_window)
    claimed = 0
    submitted = 0
    accepted = 0
    on_time = 0
    late = 0
    not_submitted = 0
    awaiting_review = 0
    missing_responsible = 0
    distinct_leaders_took: set[int] = set()
    review_wait_hours: list[float] = []

    now_utc = datetime.now(timezone.utc)
    by_direction: dict[int | None, int] = {}
    by_type: dict[str, int] = {}

    for t in tasks_in_window:
        t_parts = [p for p in parts_by_task.get(t.id, []) if p.status in {"joined", "accepted", "completed"}]
        t_subs = subs_by_task.get(t.id, [])
        if t.assignee_id is not None or t_parts:
            claimed += 1
        if t.id in leaders_task_ids:
            for p in t_parts:
                distinct_leaders_took.add(p.user_id)
            if t.assignee_id is not None:
                distinct_leaders_took.add(t.assignee_id)
        if t_subs:
            submitted += 1
            first_sub_at = _utc(t_subs[0].created_at)
            due = _utc(t.deadline)
            if due is not None and first_sub_at is not None:
                if first_sub_at <= due:
                    on_time += 1
                else:
                    late += 1
            elif first_sub_at is not None:
                on_time += 1
            for sub in t_subs:
                sub_created = _utc(sub.created_at)
                if sub_created is None:
                    continue
                if sub.status == "pending":
                    review_wait_hours.append((now_utc - sub_created).total_seconds() / 3600.0)
                elif sub.updated_at is not None:
                    sub_done = _utc(sub.updated_at)
                    if sub_done and sub_done >= sub_created:
                        review_wait_hours.append((sub_done - sub_created).total_seconds() / 3600.0)
        else:
            if t.status not in TERMINAL:
                not_submitted += 1
        if t.status == TaskStatus.COMPLETED:
            accepted += 1
        if t.status == TaskStatus.REVIEW:
            awaiting_review += 1
        if t.assignee_id is None and t.status not in TERMINAL:
            missing_responsible += 1

        by_direction[t.direction_id] = by_direction.get(t.direction_id, 0) + 1
        kind_label = "Лидерам" if t.id in leaders_task_ids else ("Конкурс" if t.task_type == "challenge" else "Персональное")
        by_type[kind_label] = by_type.get(kind_label, 0) + 1

    dir_ids = [did for did in by_direction if did is not None]
    dir_names = (
        {d.id: d.name for d in (await session.scalars(select(Direction).where(Direction.id.in_(dir_ids)))).all()}
        if dir_ids
        else {}
    )
    avg_review_hours = round(sum(review_wait_hours) / len(review_wait_hours), 1) if review_wait_hours else None

    return {
        "issued": issued,
        "issued_prev": prev_issued,
        "claimed": claimed,
        "submitted": submitted,
        "accepted": accepted,
        "on_time": on_time,
        "late": late,
        "on_time_rate": _ratio(on_time, on_time + late),
        "not_submitted": not_submitted,
        "awaiting_review": awaiting_review,
        "missing_responsible": missing_responsible,
        "leaders_active_count": len(distinct_leaders_took),
        "avg_review_wait_hours": avg_review_hours,
        "by_direction": [
            {"direction_id": did, "name": dir_names.get(did, "Общее") if did else "Без направления", "count": cnt}
            for did, cnt in sorted(by_direction.items(), key=lambda x: -x[1])
        ],
        "by_type": [{"type": k, "count": v} for k, v in sorted(by_type.items(), key=lambda x: -x[1])],
    }


async def _broadcasts_metrics(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    prev_start: datetime,
    prev_end: datetime,
) -> dict[str, Any]:
    campaigns = list(
        (
            await session.scalars(
                select(Broadcast)
                .where(Broadcast.created_at >= start, Broadcast.created_at < end)
                .order_by(Broadcast.id.desc())
                .limit(50)
            )
        ).all()
    )
    prev_count = int(
        await session.scalar(
            select(func.count(Broadcast.id)).where(Broadcast.created_at >= prev_start, Broadcast.created_at < prev_end)
        )
        or 0
    )
    total_audience = 0
    total_sent = 0
    total_errors = 0
    items = []
    for c in campaigns:
        f = c.audience_filter_json or {}
        recipients = f.get("recipients") or []
        audience_n = len(recipients) if isinstance(recipients, list) else int(f.get("recipient_count") or 0)
        sent_n = int(
            await session.scalar(
                select(func.count(NotificationDelivery.id)).where(
                    NotificationDelivery.delivery_key.like(f"%broadcast:{c.id}:%"),
                    NotificationDelivery.status == "sent",
                )
            )
            or 0
        )
        err_n = int(
            await session.scalar(
                select(func.count(NotificationDelivery.id)).where(
                    NotificationDelivery.delivery_key.like(f"%broadcast:{c.id}:%"),
                    NotificationDelivery.status.in_(["failed", "blocked", "unreachable", "uncertain"]),
                )
            )
            or 0
        )
        acks = int(
            await session.scalar(
                select(func.count(BroadcastAcknowledgement.id)).where(BroadcastAcknowledgement.broadcast_id == c.id)
            )
            or 0
        )
        total_audience += audience_n
        total_sent += sent_n
        total_errors += err_n
        items.append({
            "id": c.id,
            "title": c.title,
            "status": str(c.status),
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "audience": audience_n,
            "sent": sent_n,
            "errors": err_n,
            "acks": acks,
        })

    return {
        "campaigns_count": len(campaigns),
        "campaigns_count_prev": prev_count,
        "total_audience": total_audience,
        "total_sent": total_sent,
        "total_errors": total_errors,
        "delivery_rate": _ratio(total_sent, total_sent + total_errors),
        "campaigns": items[:20],
    }


@router.get("")
async def read_analytics_blocks(
    period: Literal["7d", "30d", "custom"] = Query("7d"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    _admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    try:
        start, end, prev_start, prev_end, d_start, d_end, incomplete = _resolve_window(
            period, start_date, end_date, settings.timezone
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    return {
        "period": {
            "kind": period,
            "start_date": d_start.isoformat(),
            "end_date": d_end.isoformat(),
            "timezone": settings.timezone,
            "incomplete_period": incomplete,
        },
        "community": await _community_metrics(session, start, end, prev_start, prev_end, d_start, d_end, settings.timezone),
        "events": await _events_metrics(session, start, end, prev_start, prev_end, d_start, d_end),
        "tasks_leaders": await _tasks_leaders_metrics(session, start, end, prev_start, prev_end),
        "broadcasts": await _broadcasts_metrics(session, start, end, prev_start, prev_end),
    }


@router.get("/{block}/items")
async def read_analytics_block_items(
    block: BlockKey,
    period: Literal["7d", "30d", "custom"] = Query("7d"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    _admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    try:
        start, end, _ps, _pe, d_start, d_end, _inc = _resolve_window(
            period, start_date, end_date, settings.timezone
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    if block == "community":
        rows = (
            await session.scalars(
                select(User)
                .where(User.created_at >= start, User.created_at < end)
                .order_by(User.created_at.desc(), User.id.desc())
                .offset(offset)
                .limit(limit + 1)
            )
        ).all()
        items = [
            {
                "id": u.id,
                "title": f"{u.first_name} {u.last_name or ''}".strip(),
                "status": str(u.application_status),
                "date": u.created_at.isoformat() if u.created_at else None,
            }
            for u in rows[:limit]
        ]
        return {"block": block, "items": items, "has_more": len(rows) > limit, "offset": offset}

    if block == "events":
        rows = (
            await session.scalars(
                select(Event)
                .where(Event.event_date >= d_start, Event.event_date <= d_end)
                .order_by(Event.event_date.desc(), Event.id.desc())
                .offset(offset)
                .limit(limit + 1)
            )
        ).all()
        items = [
            {"id": e.id, "title": e.title, "status": str(e.status), "date": e.event_date.isoformat()}
            for e in rows[:limit]
        ]
        return {"block": block, "items": items, "has_more": len(rows) > limit, "offset": offset}

    if block == "tasks_leaders":
        rows = (
            await session.scalars(
                select(Task)
                .where(Task.created_at >= start, Task.created_at < end)
                .order_by(Task.id.desc())
                .offset(offset)
                .limit(limit + 1)
            )
        ).all()
        items = [
            {
                "id": t.id,
                "title": t.title,
                "status": str(t.status),
                "deadline": t.deadline.isoformat() if t.deadline else None,
                "event_id": task_meta(t).get("event_id"),
            }
            for t in rows[:limit]
        ]
        return {"block": block, "items": items, "has_more": len(rows) > limit, "offset": offset}

    rows = (
        await session.scalars(
            select(Broadcast)
            .where(Broadcast.created_at >= start, Broadcast.created_at < end)
            .order_by(Broadcast.id.desc())
            .offset(offset)
            .limit(limit + 1)
        )
    ).all()
    items = [
        {
            "id": b.id,
            "title": b.title,
            "status": str(b.status),
            "date": b.created_at.isoformat() if b.created_at else None,
        }
        for b in rows[:limit]
    ]
    return {"block": block, "items": items, "has_more": len(rows) > limit, "offset": offset}
