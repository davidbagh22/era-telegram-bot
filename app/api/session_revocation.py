"""Per-user revocation of Mini App session tokens.

Session tokens are stateless HMAC tokens (``app.api.security``). Blocking or
archiving a user already rejects their next request (checked against the DB
in ``get_current_user``), but an unblock inside the token TTL would revive an
old, possibly leaked token. On every access-status change we store
"sessions issued at or before <now, in ms> are invalid" in Redis; the marker lives
for one token TTL, after which every older token has expired anyway.
"""
from __future__ import annotations

import logging
import time

logger = logging.getLogger(__name__)

SESSION_TTL_SECONDS = 3600


def _key(telegram_id: int) -> str:
    return f"era:session:revoked_before:{telegram_id}"


def redis_from_app(app) -> object | None:
    dispatcher = getattr(getattr(app, "state", None), "dispatcher", None)
    return getattr(getattr(dispatcher, "storage", None), "redis", None)


async def revoke_user_sessions(redis, telegram_id: int | None) -> bool:
    """Invalidate every session token already issued to ``telegram_id``."""
    if redis is None or not telegram_id:
        return False
    try:
        await redis.set(
            _key(telegram_id), int(time.time() * 1000), ex=SESSION_TTL_SECONDS + 60
        )
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("Session revocation not stored (redis unavailable): %s", type(exc).__name__)
        return False


async def is_session_revoked(redis, telegram_id: int, issued_at_ms: int | None) -> bool:
    """True when the token was issued at/before the user's revocation marker.

    Redis errors fail open: the DB-backed is_blocked/is_archived check in
    ``get_current_user`` still applies to every request.
    """
    if redis is None:
        return False
    try:
        raw = await redis.get(_key(telegram_id))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Session revocation check skipped (redis unavailable): %s", type(exc).__name__)
        return False
    if raw is None:
        return False
    try:
        revoked_before = int(raw)
    except (TypeError, ValueError):
        return False
    return (issued_at_ms or 0) <= revoked_before
