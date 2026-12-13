"""Community timezone helpers (settings.timezone, Asia/Yerevan by default).

The server runs in UTC; "today" for members must follow Yerevan time.
"""

from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Asia/Yerevan"


@lru_cache(maxsize=1)
def community_tz() -> ZoneInfo:
    try:
        from app.config import get_settings

        name = get_settings().timezone
    except ValueError:  # settings not configured (isolated tests without env)
        name = DEFAULT_TIMEZONE
    return ZoneInfo(name or DEFAULT_TIMEZONE)


def local_today() -> date:
    return datetime.now(community_tz()).date()
