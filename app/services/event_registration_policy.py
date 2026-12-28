"""Registration deadlines shared by the Mini App and Telegram bot."""

import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.database.event_experience import EventExperience
from app.database.models import Event


def event_has_ended(event: Event, experience: EventExperience | None, now: datetime) -> bool:
    local = now.astimezone(ZoneInfo("Asia/Yerevan"))
    end_time = experience.end_time if experience else None
    if end_time is None:
        return event.event_date < local.date()
    # Match the calendar export, including events that cross midnight.
    end = datetime.combine(event.event_date, end_time, tzinfo=local.tzinfo)
    if end_time <= event.event_time:
        end += timedelta(days=1)
    return local >= end


def registration_is_closed(
    experience: EventExperience | None, *, now: datetime | None = None, event: Event | None = None
) -> bool:
    now = now if now is not None else datetime.now(timezone.utc)
    if os.getenv("ERA27_EVENT_END") == "1" and event is not None and event_has_ended(event, experience, now):
        return True
    if experience is None or experience.registration_close_at is None:
        return False
    deadline = experience.registration_close_at
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    return deadline <= now
