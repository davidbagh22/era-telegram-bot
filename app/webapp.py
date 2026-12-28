from __future__ import annotations

import asyncio
import hmac
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import aiogram
from aiogram import Bot as AiogramBot
from aiogram.client.default import DefaultBotProperties
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
    MenuButtonDefault,
    MenuButtonWebApp,
    Update,
    WebAppInfo,
)
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.responses import Response
from starlette.types import Scope

from app.api.v1.router import api_router
from app.bot import create_bot, create_dispatcher
from app.config import get_settings
from app.database.session import create_engine_and_sessionmaker
from app.observability import init_sentry
from app.request_context import RequestIDLogFilter, new_request_id, request_id_var
from app.services.ai_service import AIService
from app.services.chat_permissions_service import enforce_general_chat_writable
from app.services.era27_inbox import WebhookInbox
from app.services.general_chat_menu_service import ensure_general_chat_miniapp_menu
from app.services.scheduler_service import create_scheduler
from app.services.seed_service import seed_reference_data
from app.services.system_scheduler import add_system_jobs


class _CommissionCompatBot(AiogramBot):
    """Compatibility adapter for the isolated Commission bot."""

    def __init__(self, token: str, parse_mode=None, **kwargs):
        if parse_mode is not None and "default" not in kwargs:
            kwargs["default"] = DefaultBotProperties(parse_mode=parse_mode)
        super().__init__(token=token, **kwargs)


# aiogram >=3.7 removed Bot(parse_mode=...). Keep the Commission module isolated
# without changing ERA's bot construction.
_original_aiogram_bot = aiogram.Bot
aiogram.Bot = _CommissionCompatBot
try:
    from app.commission_bot_plus import run_commission_bot_plus as run_commission_bot
finally:
    aiogram.Bot = _original_aiogram_bot


logger = logging.getLogger(__name__)


def _warn_if_webhook_secret_missing(secret: str) -> None:
    """Report why Telegram webhook registration is disabled."""
    if not secret:
        logger.warning(
            "SECURITY: WEBHOOK_SECRET is not configured. Telegram webhook "
            "updates cannot be authenticated. Set it to enable webhook registration."
        )

DEPLOYED_COMMIT = os.environ.get("RENDER_GIT_COMMIT", "unknown")[:7]

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


class _MiniAppStaticFiles(StaticFiles):
    """Serve hashed assets with long cache lifetime and index.html without caching."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if path.replace(os.sep, "/").startswith("assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


def _mount_frontend(app: FastAPI, dist_dir: Path) -> None:
    """Serve hashed assets and the Mini App when it was built."""
    if dist_dir.is_dir():
        app.mount("/app", _MiniAppStaticFiles(directory=str(dist_dir), html=True), name="miniapp")
    else:
        logger.warning(
            "Mini App static files not found at %s; run `npm run build` in "
            "frontend/ to serve it locally",
            dist_dir,
        )


USER_COMMANDS = [
    BotCommand(command="start", description="Запустить ЭРА"),
    BotCommand(command="navigation", description="Навигация по ЭРА"),
    BotCommand(command="contact", description="Связь с командой"),
]

GAME_GROUP_COMMANDS = [
    BotCommand(command="games", description="Открыть игры ЭРА"),
    BotCommand(command="play", description="Запустить игру ЭРА"),
    BotCommand(command="spy", description="Создать игру «Шпион»"),
]

ADMIN_COMMANDS = USER_COMMANDS + [
    BotCommand(command="status", description="Состояние системы"),
    BotCommand(command="backup", description="Резервные копии"),
    BotCommand(command="org", description="Состояние организации"),
    BotCommand(command="version", description="Версия запущенного бота"),
]


def _chat_menu_button(miniapp_url: str) -> MenuButtonWebApp | MenuButtonDefault:
    """Persistent Mini App button in the bot's private chat."""
    if not miniapp_url:
        return MenuButtonDefault()
    return MenuButtonWebApp(text="Открыть ЭРА", web_app=WebAppInfo(url=miniapp_url))


def _menu_button_matches(expected, actual) -> bool:
    if expected.type == "web_app":
        return actual.type == "web_app" and expected.web_app.url == actual.web_app.url
    return actual.type in ("default", "commands")


def _menu_button_target_matches(expected, actual) -> bool:
    """Compare only the app target for diagnostics, never verify a release.

    Telegram can retain an older v build marker after a successful set call.
    The WebView might still use that release, even with no-cache HTML. Only
    _menu_button_matches may verify the exact current launch URL. Preserve
    all other query entries (including blanks, duplicates and order).
    """
    from urllib.parse import parse_qsl, urlsplit

    if expected.type != "web_app":
        return _menu_button_matches(expected, actual)
    if actual.type != "web_app":
        return False

    def target(url):
        parsed = urlsplit(url)
        query = tuple(
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if key != "v"
        )
        return parsed.scheme, parsed.netloc, parsed.path, query, parsed.fragment

    return target(expected.web_app.url) == target(actual.web_app.url)


def _menu_button_mismatch_reason(expected, actual) -> str:
    """Safe diagnostic codes: never log the configured URL or query values."""
    from urllib.parse import urlsplit
    if _menu_button_matches(expected, actual):
        return 'match'
    if expected.type != 'web_app' or actual.type != 'web_app':
        return 'type'
    wanted, observed = urlsplit(expected.web_app.url), urlsplit(actual.web_app.url)
    if (wanted.scheme, wanted.netloc) != (observed.scheme, observed.netloc):
        return 'origin'
    if wanted.path != observed.path:
        return 'path'
    if _menu_button_target_matches(expected, actual):
        return 'release_version'
    return 'query_or_fragment'


async def _set_and_verify_menu_button(bot, expected):
    """Telegram's read-back can briefly return the previous release URL."""
    await bot.set_chat_menu_button(menu_button=expected)
    actual = await bot.get_chat_menu_button()
    for delay in (0.2, 0.5, 1.0, 2.0, 4.0):
        if _menu_button_matches(expected, actual):
            break
        if delay >= 1.0 and actual.type != 'web_app':
            break
        await asyncio.sleep(delay)
        actual = await bot.get_chat_menu_button()
    return actual, _menu_button_matches(expected, actual)


async def _configure_command_scopes(bot, settings) -> None:
    """Expose the game launcher in the community group command menu."""
    await bot.set_my_commands([])
    await bot.set_my_commands(USER_COMMANDS, scope=BotCommandScopeAllPrivateChats())
    await bot.set_my_commands([], scope=BotCommandScopeAllGroupChats())

    group_chat_ids = {
        settings.general_chat_id,
        settings.internal_department_chat_id,
        settings.external_department_chat_id,
        settings.leaders_chat_id,
    }
    for chat_id in group_chat_ids:
        if chat_id:
            commands = GAME_GROUP_COMMANDS if int(chat_id) == settings.general_chat_id else []
            await bot.set_my_commands(commands, scope=BotCommandScopeChat(chat_id=int(chat_id)))

    for admin_id in settings.admin_ids:
        await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=admin_id))


async def _restore_era_user_after_reset(engine) -> None:
    """Repair the ERA profile affected by the mistaken maintenance reset."""
    raw_telegram_id = os.environ.get("ERA_RESTORE_TELEGRAM_ID", "").strip()
    if not raw_telegram_id:
        return
    try:
        telegram_id = int(raw_telegram_id)
    except ValueError:
        logger.error("ERA_RESTORE_TELEGRAM_ID is not a valid integer")
        return
    synthetic_id = -(telegram_id * 1000000 + 10)
    async with engine.begin() as connection:
        row = (
            await connection.execute(
                text(
                    """
                    UPDATE public.users
                    SET telegram_id = :telegram_id,
                        is_archived = FALSE,
                        archived_at = NULL,
                        archived_by = NULL,
                        updated_at = NOW()
                    WHERE id = 10
                      AND telegram_id = :synthetic_id
                      AND username = 'davidbs2'
                    RETURNING id
                    """
                ),
                {"telegram_id": telegram_id, "synthetic_id": synthetic_id},
            )
        ).first()
    if row:
        logger.warning("ERA user state restored after maintenance reset")


async def _apply_commission_user_reset(engine) -> None:
    """Delete a Commission test profile so that Telegram account can onboard again."""
    raw_telegram_id = os.environ.get("COMMISSION_RESET_TELEGRAM_ID", "").strip()
    if not raw_telegram_id:
        return
    try:
        telegram_id = int(raw_telegram_id)
    except ValueError:
        logger.error("COMMISSION_RESET_TELEGRAM_ID is not a valid integer")
        return

    async with engine.begin() as connection:
        row = (
            await connection.execute(
                text(
                    """
                    DELETE FROM commission.users
                    WHERE telegram_id = :telegram_id
                      AND role = 'viewer'
                    RETURNING telegram_id
                    """
                ),
                {"telegram_id": telegram_id},
            )
        ).first()
    if row:
        logger.warning("Commission viewer profile reset for re-registration")
    else:
        logger.info("Commission user reset found no matching viewer profile")


async def _apply_commission_registration_reset(engine) -> None:
    """Reset one Commission viewer profile for a clean onboarding test; ERA data is untouched."""
    raw_telegram_id = os.environ.get("COMMISSION_RESET_TELEGRAM_ID", "").strip()
    if not raw_telegram_id:
        return
    try:
        telegram_id = int(raw_telegram_id)
    except ValueError:
        logger.error("COMMISSION_RESET_TELEGRAM_ID is not a valid integer")
        return

    async with engine.begin() as connection:
        row = (
            await connection.execute(
                text(
                    """
                    UPDATE commission.users
                    SET onboarding_complete=FALSE,
                        registration_name=NULL,
                        last_name=NULL,
                        age=NULL,
                        email=NULL,
                        country_code=NULL,
                        country_name=NULL,
                        city=NULL,
                        participant_profile_complete=FALSE,
                        consent_at=NULL,
                        registration_consent_at=NULL,
                        profile_updated_at=NULL,
                        updated_at=NOW()
                    WHERE telegram_id=:telegram_id
                      AND role='viewer'
                    RETURNING telegram_id
                    """
                ),
                {"telegram_id": telegram_id},
            )
        ).first()
    if row:
        logger.warning("Commission viewer profile reset for fresh registration")
    else:
        logger.info("Commission registration reset found no matching viewer profile")


async def _ensure_commission_owner(engine) -> None:
    """Seed the configured owner after the Commission schema is initialized."""
    raw_owner_id = os.environ.get("COMMISSION_OWNER_TELEGRAM_ID", "").strip()
    if not raw_owner_id or not os.environ.get("COMMISSION_BOT_TOKEN", "").strip():
        return
    try:
        owner_id = int(raw_owner_id)
    except ValueError:
        logger.error("COMMISSION_OWNER_TELEGRAM_ID is not a valid integer")
        return

    for attempt in range(30):
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text(
                        """
                        INSERT INTO commission.users(
                            telegram_id, role, onboarding_complete,
                            telegram_opt_in, country_code, country_name,
                            consent_at, updated_at
                        )
                        VALUES (
                            :telegram_id, 'owner', TRUE,
                            TRUE, 'AM', '🇦🇲 Армения',
                            NOW(), NOW()
                        )
                        ON CONFLICT (telegram_id)
                        DO UPDATE SET
                            role='owner',
                            onboarding_complete=TRUE,
                            telegram_opt_in=TRUE,
                            country_code=COALESCE(commission.users.country_code, 'AM'),
                            country_name=COALESCE(commission.users.country_name, '🇦🇲 Армения'),
                            consent_at=COALESCE(commission.users.consent_at, NOW()),
                            updated_at=NOW()
                        """
                    ),
                    {"telegram_id": owner_id},
                )
            logger.info("Commission owner account ensured")
            return
        except Exception:
            if attempt == 29:
                logger.exception("Could not seed Commission owner account")
                return
            await asyncio.sleep(1)



def _log_commission_task_result(task: asyncio.Task) -> None:
    if task.cancelled():
        return
    try:
        exc = task.exception()
    except asyncio.CancelledError:
        return
    if exc is not None:
        logger.error(
            "Commission bot background task stopped unexpectedly: %s",
            exc,
            exc_info=(type(exc), exc, exc.__traceback__),
        )
    else:
        logger.info("Commission bot background task exited")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.assert_safe_for_deployment()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | [%(request_id)s] | %(message)s",
    )
    for handler in logging.getLogger().handlers:
        handler.addFilter(RequestIDLogFilter())
    logger.info("Starting ERA bot, commit=%s", DEPLOYED_COMMIT)
    init_sentry(release=os.environ.get("RENDER_GIT_COMMIT") or None)

    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    async with session_factory() as session:
        await seed_reference_data(session, settings)



    bot = create_bot(settings, session_factory)
    dispatcher = create_dispatcher(settings, session_factory)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.bot = bot
    app.state.dispatcher = dispatcher

    async def dispatch_queued(payload: dict) -> None:
        update = Update.model_validate(payload, context={"bot": bot})
        await dispatcher.feed_update(bot, update, era_inbox_dispatch=True)

    inbox_task = None
    app.state.webhook_inbox = None
    app.state.webhook_inbox = WebhookInbox.configured(engine, bot.id, dispatch_queued)
    if app.state.webhook_inbox is not None:
        await app.state.webhook_inbox.prepare()

    from app.services.registration_reset_service import apply_registration_reset
    reset_status = await apply_registration_reset(settings, session_factory, dispatcher.storage, bot.id)
    if reset_status != "disabled":
        logger.info("ERA registration reset operation: %s", reset_status)

    fixed, failed = await enforce_general_chat_writable(bot, settings, session_factory)
    logger.info("General chat write permissions enforced: fixed=%s failed=%s", fixed, failed)

    menu_ok = await ensure_general_chat_miniapp_menu(
        bot,
        settings.general_chat_id,
        session_factory,
    )
    logger.info("General chat direct Mini App menu enforced: ok=%s", menu_ok)

    # FSM is durable user data. Never clear Redis during application startup.

    app.state.ai_service = AIService(settings)
    # E2E exercises real user/API flows on a throwaway SQLite database.
    # Background scheduled writes would race with the tests and cause SQLite
    # database-is-locked failures. Production can never activate this flag.
    e2e_quiet = (
        settings.dev_auth_enabled
        and not settings.is_render_deployment
        and os.environ.get("E2E_DISABLE_BACKGROUND_JOBS", "") == "1"
    )
    scheduler = None if e2e_quiet else create_scheduler(bot, settings, session_factory)

    # Legacy editorial automation had a morning + evening slot and a recovery
    # loop. It is deliberately removed from the live scheduler. The only public
    # editorial cadence is now run_daily_public_content: channel only.
    # Quotes in the general chat are disabled, including legacy/manual delivery.
    if scheduler is not None:
        for legacy_job_id in (
            "general-content-morning",
            "general-content-evening",
            "general-content-recovery",
        ):
            scheduler.remove_job(legacy_job_id)
        add_system_jobs(scheduler, bot, settings, session_factory)
    from app.scheduler_leader import supervise_scheduler

    scheduler_leader_task = (
        asyncio.create_task(supervise_scheduler(scheduler, engine), name="scheduler-leader")
        if scheduler is not None
        else None
    )
    app.state.scheduler = scheduler
    app.state.scheduler_supervisor = scheduler_leader_task
    if os.environ.get("ERA27_DIAGNOSTICS") == "1":
        dispatcher["era27_state"] = app.state
    app.state.bot_diagnostics = {"error": "webhook_not_configured"}

    await _restore_era_user_after_reset(engine)
    await _apply_commission_user_reset(engine)

    await _apply_commission_registration_reset(engine)

    commission_task = asyncio.create_task(
        asyncio.sleep(0) if e2e_quiet else run_commission_bot(settings.database_url),
        name="commission-bot",
    )
    if not e2e_quiet:
        commission_task.add_done_callback(_log_commission_task_result)
    commission_owner_task = asyncio.create_task(
        asyncio.sleep(0) if e2e_quiet else _ensure_commission_owner(engine),
        name="commission-owner-seed",
    )

    try:
        base_url = settings.effective_base_url
        if base_url:
            webhook_secret = settings.effective_webhook_secret
            if webhook_secret:
                webhook_url = f"{base_url}/telegram/webhook?v=2.1.0"
                await bot.set_webhook(
                    webhook_url,
                    secret_token=webhook_secret,
                    allowed_updates=dispatcher.resolve_used_update_types(),
                    drop_pending_updates=False,
                )
                logger.info("Telegram webhook configured with secret authentication: %s", webhook_url)
            else:
                _warn_if_webhook_secret_missing(webhook_secret)
            expected_menu_button = _chat_menu_button(settings.effective_miniapp_url)
            actual_menu_button, menu_button_verified = await _set_and_verify_menu_button(bot, expected_menu_button)
            menu_button_target_verified = _menu_button_target_matches(expected_menu_button, actual_menu_button)
            menu_button_status = (
                "verified" if menu_button_verified
                else "stale_release" if menu_button_target_verified
                else "mismatch"
            )
            me = await bot.get_me()
            if menu_button_verified:
                logger.info(
                    "Chat menu button verified: bot=@%s type=%s",
                    me.username,
                    actual_menu_button.type,
                )
            elif menu_button_target_verified:
                logger.warning(
                    "Chat menu button app target verified; release URL refresh pending: bot=@%s type=%s",
                    me.username,
                    actual_menu_button.type,
                )
            else:
                logger.error(
                    "Chat menu button mismatch: bot=@%s expected type=%s got type=%s reason=%s "
                    "— Telegram did not store the configuration we sent",
                    me.username,
                    expected_menu_button.type,
                    actual_menu_button.type,
                    _menu_button_mismatch_reason(expected_menu_button, actual_menu_button),
                )
            app.state.bot_diagnostics = {
                "bot_id": me.id,
                "bot_username": me.username,
                "menu_button_type": actual_menu_button.type,
                "menu_button_verified": menu_button_verified,
                "menu_button_release_verified": menu_button_verified,
                "menu_button_target_verified": menu_button_target_verified,
                "menu_button_status": menu_button_status,
                "menu_button_mismatch_reason": _menu_button_mismatch_reason(expected_menu_button, actual_menu_button),
                "miniapp_configured": bool(settings.effective_miniapp_url),
                "webhook_host": base_url,
            }
            await _configure_command_scopes(bot, settings)
        else:
            logger.warning("PUBLIC_BASE_URL is not set; Telegram webhook is disabled")
        if app.state.webhook_inbox is not None:
            inbox_task = asyncio.create_task(app.state.webhook_inbox.run(), name="webhook-inbox")
            app.state.inbox_task = inbox_task
        yield
    finally:
        if inbox_task is not None:
            app.state.webhook_inbox.stop()
            try:
                await asyncio.wait_for(inbox_task, timeout=10)
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise
                logger.error("Webhook worker cancelled before shutdown")
            except asyncio.TimeoutError:
                logger.error("Webhook worker interrupted; inspect processing receipts")
            except Exception:  # noqa: BLE001 - no payload in shutdown logs
                logger.error("Webhook worker failed during shutdown")
        for task in (commission_owner_task, commission_task):
            if not task.done():
                task.cancel()
        for task in (commission_owner_task, commission_task):
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("Commission background task shutdown error")
        if scheduler_leader_task is not None:
            if not scheduler_leader_task.done():
                scheduler_leader_task.cancel()
            try:
                await scheduler_leader_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 — shutdown must continue
                pass
            if scheduler is not None and scheduler.running:
                scheduler.shutdown(wait=False)
        await dispatcher.storage.close()
        from app.middlewares.telegram_analytics import drain_sent_observations
        await drain_sent_observations()
        await bot.session.close()
        await engine.dispose()


app = FastAPI(
    title="ERA Telegram Bot Service",
    version="2.1.0",
    lifespan=lifespan,
    docs_url=None,
    openapi_url=None,
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = new_request_id(request.headers.get("X-Request-ID"))
    token = request_id_var.set(request_id)
    try:
        response = await call_next(request)
    finally:
        request_id_var.reset(token)
    response.headers["X-Request-ID"] = request_id
    return response


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    # API responses include session tokens, contact details and downloadable
    # personal-data exports. Never let browsers/shared proxies retain them,
    # including authentication errors. Static hashed assets keep their cache.
    poster_id = request.url.path.removeprefix("/api/v1/event-posters/")
    public_poster = (
        request.url.path.startswith("/api/v1/event-posters/")
        and poster_id.isascii() and poster_id.isdecimal()
        and response.status_code == 200
        and response.headers.get("Content-Type", "").startswith("image/")
        and response.headers.get("Cache-Control") == "public, max-age=300"
    )
    if (request.url.path == "/api" or request.url.path.startswith("/api/")) and not public_poster:
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    # Telegram Web embeds the Mini App from another origin. SAMEORIGIN on
    # its entry document blocks that legitimate client. Restrict framing
    # with an exact-origin CSP instead; do not allow arbitrary HTTPS sites.
    if request.url.path == "/app" or request.url.path.startswith("/app/"):
        response.headers["Content-Security-Policy"] = (
            "frame-ancestors 'self' https://web.telegram.org"
        )
        if "X-Frame-Options" in response.headers:
            del response.headers["X-Frame-Options"]
    else:
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
    # Uvicorn only trusts proxy headers from 127.0.0.1 by default, so behind
    # Render the ASGI scheme is "http" and HSTS was never sent. Browsers ignore
    # HSTS on plain HTTP, so honouring a forged X-Forwarded-Proto is harmless.
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[-1].strip().lower()
    if request.url.scheme == "https" or forwarded_proto == "https":
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    return response


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "version": "2.1.0", "commit": DEPLOYED_COMMIT}


@app.get("/ready")
async def ready(request: Request) -> dict[str, str]:
    session_factory = getattr(request.app.state, "session_factory", None)
    if session_factory is None:
        raise HTTPException(status_code=503, detail="not_ready")
    try:
        async with session_factory() as session:
            await session.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Readiness check failed: database unreachable")
        raise HTTPException(status_code=503, detail="database_unavailable") from None
    worker = getattr(request.app.state, "inbox_task", None)
    if worker is not None and worker.done():
        raise HTTPException(status_code=503, detail="runtime_unavailable")
    if os.environ.get("ERA27_READINESS") == "1":
        from app.services.era27_control import readiness
        issues = await readiness(request.app.state)
        # A standby cannot acquire the leadership lock until the old
        # deployment drains. Only supervisor failure should block handover.
        blocking = set(issues) - {"scheduler"}
        if blocking:
            raise HTTPException(status_code=503, detail="runtime_unavailable")
    return {"status": "ready"}


app.include_router(api_router)
_mount_frontend(app, FRONTEND_DIST)


@app.post("/telegram/webhook", include_in_schema=False)
async def telegram_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    secret: str | None = Header(default=None, alias="X-Telegram-Bot-Api-Secret-Token"),
) -> dict[str, bool]:
    expected_secret = request.app.state.settings.effective_webhook_secret
    if not expected_secret:
        raise HTTPException(status_code=503, detail="Webhook authentication is not configured")
    if not hmac.compare_digest((secret or "").encode(), expected_secret.encode()):
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    try:
        payload = await request.json()
        update = Update.model_validate(payload, context={"bot": request.app.state.bot})
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid Telegram update") from None
    inbox = getattr(request.app.state, "webhook_inbox", None)
    if inbox is not None:
        try:
            await inbox.put({**payload, "update_id": update.update_id})
        except Exception:  # noqa: BLE001 - keep the payload out of logs
            logger.error("Webhook receipt could not be persisted")
            raise HTTPException(status_code=503, detail="Webhook inbox unavailable") from None
        return {"ok": True}
    background_tasks.add_task(
        request.app.state.dispatcher.feed_update,
        request.app.state.bot,
        update,
    )
    return {"ok": True}
