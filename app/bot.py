from app.handlers import anniversary, event_registration_link
from app.handlers.leaders_native import router as leaders_native_router
from app.handlers.leaders_broadcast import router as leaders_broadcast_router
from app.handlers.leaders_workspace import router as leaders_workspace_router
from app.handlers.pulse_private import router as pulse_private_router
from app.handlers.book_club import router as book_club_router 
from app.handlers.era_game_room import router as era_game_room_router
from app.handlers.era_spyfall import router as era_spyfall_router
from app.handlers.era_leisure import router as era_leisure_router
import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import ErrorEvent, Message

from app.config import Settings
from app.handlers import (
    chat,
    chat_binding,
    chat_faq,
    chat_unlock,
    department_picker,
    recruitment_2027,
    emergency,
    general_chat_navigation,
    leader_event_photo,
    media_chat_files,
    media_management,
    referrals,
    registration,
    start,
)
from app.handlers.admin import router as admin_router, project_review_router
from app.handlers.leader import router as leader_router
from app.handlers.leader_chat_workcenter import router as leader_chat_workcenter_router
from app.handlers.participant import router as participant_router
from app.middlewares.telegram_analytics import TelegramAnalyticsMiddleware, TelegramSentAnalyticsMiddleware, router as telegram_analytics_router
from app.middlewares.auth import DatabaseAuthMiddleware
from app.middlewares.faq_context import FaqContextMiddleware
from app.middlewares.community_identity import CommunityIdentityMiddleware
from app.middlewares.legacy_keyboard_cleanup import LegacyKeyboardCleanupMiddleware
from app.middlewares.media_chat_activity import MediaChatActivityMiddleware
from app.middlewares.referral_chat_reward import ReferralChatRewardMiddleware
from app.middlewares.subscription_check import SubscriptionMiddleware
from app.middlewares.telegram_delivery import TelegramDeliveryMiddleware
from app.services.ai_service import AIService
from app.utils import texts

logger = logging.getLogger(__name__)


class _NoopRedisCompat:
    """Minimal Redis-shaped adapter used by webapp recovery logic in memory mode."""

    async def exists(self, *_args, **_kwargs):
        return True

    async def flushdb(self, *_args, **_kwargs):
        return True

    async def set(self, *_args, **_kwargs):
        return True


class _MemoryStorageCompat(MemoryStorage):
    """In-memory FSM storage that keeps the legacy webapp Redis hook harmless."""

    def __init__(self) -> None:
        super().__init__()
        self.redis = _NoopRedisCompat()


def create_bot(settings: Settings, session_factory=None) -> Bot:
    logger.info(
        "Feature rollout: games=%s reports=%s registration=%s event_composer=%s attendance_qr=%s review_reminders=%s support_threads=%s; reports_at=%02d:%02d Europe/Moscow",
        settings.feature_games, settings.feature_management_reports, settings.feature_quick_registration,
        settings.feature_native_event_composer, settings.feature_attendance_qr, settings.feature_review_reminders,
        settings.feature_support_threads,
        settings.management_report_hour, settings.management_report_minute,
    )
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(link_preview_is_disabled=True),
    )
    bot.session.middleware(TelegramDeliveryMiddleware())
    if session_factory is not None:
        bot.session.middleware(TelegramSentAnalyticsMiddleware(session_factory, settings))
    return bot


def create_dispatcher(settings: Settings, session_factory) -> Dispatcher:
    storage_mode = os.getenv("FSM_STORAGE_MODE", "redis").strip().lower()
    if storage_mode == "memory":
        storage = _MemoryStorageCompat()
        logger.warning(
            "FSM_STORAGE_MODE=memory: using in-memory FSM storage because external Redis is unavailable"
        )
    else:
        storage = RedisStorage.from_url(
            settings.redis_url,
            connection_kwargs={
                "socket_connect_timeout": 5,
                "socket_timeout": 5,
                "health_check_interval": 30,
            },
        )

    dispatcher = Dispatcher(storage=storage, events_isolation=storage.create_isolation() if isinstance(storage, RedisStorage) else SimpleEventIsolation())
    dispatcher["settings"] = settings
    dispatcher["ai_service"] = AIService(settings)
    dispatcher.update.outer_middleware(TelegramAnalyticsMiddleware(session_factory, settings))
    dispatcher.update.outer_middleware(DatabaseAuthMiddleware(session_factory))
    dispatcher.callback_query.outer_middleware(FaqContextMiddleware())
    dispatcher.update.outer_middleware(LegacyKeyboardCleanupMiddleware())

    subscription = SubscriptionMiddleware(settings)
    participant_router.message.outer_middleware(subscription)
    participant_router.callback_query.outer_middleware(subscription)
    leader_event_photo.router.message.outer_middleware(subscription)
    leader_event_photo.router.callback_query.outer_middleware(subscription)
    leader_router.message.outer_middleware(subscription)
    leader_router.callback_query.outer_middleware(subscription)

    referral_chat_reward = ReferralChatRewardMiddleware()
    chat.router.chat_join_request.outer_middleware(referral_chat_reward)
    chat.router.message.outer_middleware(referral_chat_reward)

    community_identity = CommunityIdentityMiddleware()
    chat.router.chat_join_request.outer_middleware(community_identity)
    chat.router.message.outer_middleware(community_identity)

    media_chat_activity = MediaChatActivityMiddleware()
    media_chat_files.router.message.outer_middleware(media_chat_activity)
    chat.router.message.outer_middleware(media_chat_activity)

    from app.services.era27_control import flags
    if flags(os.environ) - {"readiness"}:
        from app.handlers_era27 import controls
        control_router = controls()
        control_router.message.middleware(subscription)
        dispatcher.include_router(control_router)

    dispatcher.include_routers(
        telegram_analytics_router,
        emergency.persistent_navigation_router,
        department_picker.router,
        recruitment_2027.router,
        # Referral deep links are a specialised /start form and must be handled
        # before the emergency catch-all /start router, otherwise ref_<code>
        # is discarded before registration begins.
        anniversary.router,
        event_registration_link.router,
        referrals.router,
        leaders_native_router,
        leaders_broadcast_router,
        leaders_workspace_router,
        pulse_private_router,
        book_club_router, 
        era_game_room_router,
        era_spyfall_router,
        era_leisure_router,
        leader_chat_workcenter_router,
        emergency.router,
        media_management.router,
        chat_unlock.router,
        start.router,
        registration.router,
        project_review_router,
        admin_router,
        leader_event_photo.router,
        leader_router,
        participant_router,
        chat_binding.router,
        media_chat_files.router,
        general_chat_navigation.router,
        chat.router,
        chat_faq.router,
    )

    @dispatcher.error()
    async def global_error_handler(event: ErrorEvent, era_inbox_dispatch: bool = False) -> bool:
        if era_inbox_dispatch:
            raise RuntimeError("Inbox dispatch failed") from None
        logger.exception("Unhandled update error", exc_info=event.exception)
        update = event.update
        message = update.message or (
            update.callback_query.message if update.callback_query else None
        )
        if update.callback_query is not None:
            # Otherwise the button keeps its loading spinner until Telegram times out.
            try:
                await update.callback_query.answer()
            except Exception:  # noqa: BLE001 — already answered or too old
                logger.debug("callback answer after error failed", exc_info=True)
        if isinstance(message, Message):
            await message.answer(texts.UNEXPECTED_ERROR)
        return True

    return dispatcher
