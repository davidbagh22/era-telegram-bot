from __future__ import annotations

import logging
from collections.abc import AsyncIterator

from aiogram import Bot
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.security import SessionTokenError, decode_session_token
from app.api.session_revocation import is_session_revoked, redis_from_app
from app.config import Settings
from app.config import get_settings as get_app_settings
from app.database.models import User
from app.repositories.users import get_user_by_telegram_id
from app.services.digital_engagement_service import award_daily_open_once
from app.utils.constants import ApplicationStatus

logger = logging.getLogger(__name__)


def get_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_app_settings()


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yields a request-scoped session and commits on a clean exit.

    Without the explicit commit, `async with session_factory()` only ever
    closes the session — SQLAlchemy rolls back anything uncommitted on
    close. Every mutating Mini App endpoint (admin decisions, event
    registration, leader task creation, offer applications, ...) computed
    the right in-memory result and returned 200, but the write never
    reached the database: the next request opened a fresh session that
    never saw it. `app/api/v1/projects.py` had already independently
    worked around this per-endpoint (`_commit_if_possible`); this fixes it
    at the source for every route instead. Found by PR16's E2E suite: a
    seeded pending applicant kept coming back as pending after a real,
    200-OK "approve" call.
    """
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_bot(
    request: Request, settings: Settings = Depends(get_settings)
) -> Bot | None:
    """The same aiogram Bot instance the webhook uses (bot and API share one
    process/deploy — see docs/ERA_PLATFORM_PROGRESS.md). None outside the
    app's lifespan (e.g. in tests), so callers must handle that instead of
    assuming a bot is always available."""
    # Developer authentication deliberately bypasses Telegram identity. It
    # must also bypass outbound Telegram delivery: E2E uses a syntactically
    # valid dummy token, and contacting the real API would make local tests
    # slow, flaky, and capable of producing unintended side effects if a
    # developer happened to use a live token.
    if settings.dev_auth_enabled:
        return None
    return getattr(request.app.state, "bot", None)


async def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing_token")

    token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = decode_session_token(token, settings.miniapp_auth_secret)
    except SessionTokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if await is_session_revoked(
        redis_from_app(request.app), payload.telegram_id, payload.issued_at_ms
    ):
        raise HTTPException(status_code=401, detail="session_revoked")

    user = await get_user_by_telegram_id(session, payload.telegram_id)
    if user is None:
        raise HTTPException(status_code=401, detail="user_not_found")
    # Defense in depth: session identity must match the persisted Telegram id.
    if getattr(user, "telegram_id", None) != payload.telegram_id:
        raise HTTPException(status_code=401, detail="user_not_found")
    if user.is_blocked:
        raise HTTPException(status_code=403, detail="user_blocked")
    if user.is_archived:
        raise HTTPException(status_code=403, detail="user_archived")
    # Digital-engagement daily-open bonus (ToR section 5) -- the Mini App is
    # the primary surface, so every authenticated request is a candidate
    # "opened the app today" signal. Best effort: a bug here must never
    # break the actual request.
    try:
        await award_daily_open_once(session, user)
    except Exception:
        logger.exception("digital engagement award_daily_open failed for user %s", user.id)
    return user


def require_approved_user(user: User) -> None:
    app_status = getattr(user, "application_status", None)
    if (
        getattr(user, "is_blocked", False)
        or getattr(user, "is_archived", False)
        or (app_status is not None and app_status != ApplicationStatus.APPROVED)
    ):
        raise HTTPException(status_code=403, detail="approved_membership_required")
