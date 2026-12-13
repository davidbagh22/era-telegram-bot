"""Optional error monitoring (Sentry).

No-op unless the ``SENTRY_DSN`` environment variable is set, so local runs,
CI and tests never send anything. Personal data is not sent by default.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

_SENSITIVE_HEADERS = {"authorization", "cookie", "x-telegram-bot-api-secret-token", "x-telegram-init-data"}


def _scrub_event(event: dict, _hint: dict) -> dict:
    request = event.get("request")
    if isinstance(request, dict):
        headers = request.get("headers")
        if isinstance(headers, dict):
            for key in list(headers):
                if key.lower() in _SENSITIVE_HEADERS:
                    headers[key] = "[Filtered]"
        request.pop("cookies", None)
        request.pop("data", None)
    return event


def init_sentry(*, release: str | None = None) -> bool:
    """Initialise Sentry if ``SENTRY_DSN`` is configured. Returns True when enabled."""
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed; monitoring disabled")
        return False
    try:
        sentry_sdk.init(
            dsn=dsn,
            environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
            release=release or None,
            send_default_pii=False,
            traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0") or 0),
            before_send=_scrub_event,
        )
    except Exception:
        logger.exception("Sentry initialisation failed; monitoring disabled")
        return False
    logger.info("Sentry error monitoring enabled")
    return True
