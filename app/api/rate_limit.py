from __future__ import annotations

import logging
import time

from fastapi import HTTPException, Request

logger = logging.getLogger(__name__)

# In-process fallback used when Redis is missing or erroring. Per-worker only,
# but it keeps a limit in place instead of silently disabling it (fail-open).
_LOCAL_BUCKETS: dict[str, int] = {}
_LOCAL_MAX_KEYS = 10_000


def _trusted_proxy_hops(request: Request) -> int:
    settings = getattr(getattr(request.app, "state", None), "settings", None)
    hops = getattr(settings, "rate_limit_trusted_proxy_hops", 0)
    return hops if isinstance(hops, int) and hops > 0 else 0


def client_ip(request: Request) -> str:
    """Client address for rate limiting.

    With ``rate_limit_trusted_proxy_hops = N`` the N-th X-Forwarded-For entry
    from the right is used: entries left of it are client-controlled and can
    be forged to rotate buckets. With 0 (legacy) the leftmost entry is used.
    """
    fallback = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded:
        return fallback
    hops = [part.strip() for part in forwarded.split(",") if part.strip()]
    if not hops:
        return fallback
    trusted = _trusted_proxy_hops(request)
    if trusted == 0:
        return hops[0]
    return hops[-trusted] if len(hops) >= trusted else hops[0]


def _local_incr(key: str, bucket: int) -> int:
    if len(_LOCAL_BUCKETS) >= _LOCAL_MAX_KEYS:
        stale = [k for k in _LOCAL_BUCKETS if not k.endswith(f":{bucket}")]
        for k in stale:
            _LOCAL_BUCKETS.pop(k, None)
        if len(_LOCAL_BUCKETS) >= _LOCAL_MAX_KEYS:
            _LOCAL_BUCKETS.clear()
    _LOCAL_BUCKETS[key] = _LOCAL_BUCKETS.get(key, 0) + 1
    return _LOCAL_BUCKETS[key]


async def enforce_rate_limit(
    request: Request, *, key_prefix: str, limit: int, window_seconds: int
) -> None:
    """Fixed-window rate limiter backed by the bot's Redis (aiogram FSM storage).

    If Redis is unavailable or errors, falls back to an in-process counter
    so the limit still applies (per worker) instead of failing open.
    """
    dispatcher = getattr(request.app.state, "dispatcher", None)
    redis = getattr(getattr(dispatcher, "storage", None), "redis", None)

    bucket = int(time.time() // window_seconds)
    key = f"era:ratelimit:{key_prefix}:{client_ip(request)}:{bucket}"
    count: int | None = None
    # The database-backed storage has no counters: one instance serves all
    # traffic, so the in-process limit is exact and costs no queries.
    if hasattr(redis, "incr"):
        try:
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, window_seconds)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Rate limiter redis unavailable, using in-process fallback: %s",
                type(exc).__name__,
            )
            count = None
    if count is None:
        count = _local_incr(key, bucket)

    if count > limit:
        raise HTTPException(status_code=429, detail="rate_limited")
