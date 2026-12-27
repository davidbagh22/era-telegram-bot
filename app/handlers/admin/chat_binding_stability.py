from __future__ import annotations

from typing import Any

from aiogram import Bot, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import AppSetting, ChatGreeting, User
from app.handlers.chat_binding import _binding_conflict, _leaders_permission_error
from app.services.authorization_service import is_full_admin
from app.services.general_topics_service import bind_general_topic as persist_general_topic_binding
from app.states.admin import AdminSettingsStates
from app.utils import texts
from app.utils.constants import Role

router = Router(name="admin_chat_binding_stability")

CHAT_BINDINGS = {
    "era_channel": ("era_channel_id", None, "Канал ЭРА"),
    "general": ("general_chat_id", "general", "Общий чат"),
    "internal": ("internal_department_chat_id", "internal", "Внутренние связи"),
    "external": ("external_department_chat_id", "external", "Внешние связи"),
    "leaders": ("leaders_chat_id", "leaders", "Чат лидеров"),
}


def _active_permissions(user: User | None) -> set[str]:
    from app.services.authorization_service import active_global_permissions
    return active_global_permissions(user)


def _can_bind(user: User | None, settings: Settings, telegram_id: int) -> bool:
    # A configured ADMIN_IDS entry never overrides a revoked account.
    if user is not None and (user.is_blocked or user.is_archived):
        return False
    if telegram_id in settings.admin_ids:
        return True
    if not user or user.is_blocked or user.is_archived:
        return False
    if user.role == Role.ADMIN:
        return True
    return "people.manage" in _active_permissions(user)


async def _guard(message: Message, user: User | None, settings: Settings) -> bool:
    if not message.from_user or not _can_bind(user, settings, message.from_user.id):
        await message.answer(texts.NO_ACCESS)
        return False
    return True



@router.message(Command("bind_general_topic"))
async def bind_general_topic_command(
    message: Message,
    user: User | None,
    settings: Settings,
    session: AsyncSession,
    bot: Bot,
) -> None:
    """Bind a known real topic ID to a stuck general-forum creation claim."""
    if (
        not message.from_user
        or getattr(message.chat, "type", None) != "private"
        or user is None
    ):
        await message.answer(texts.NO_ACCESS)
        return
    actor = await session.scalar(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not is_full_admin(actor, settings, message.from_user.id):
        await message.answer(texts.NO_ACCESS)
        return

    parts = (message.text or "").split()
    if len(parts) != 3 or parts[1].lower() not in {"literature", "notifications", "games"}:
        await message.answer(
            "Использование: /bind_general_topic literature 26216\n"
            "Допустимые темы: literature, notifications, games. "
            "Укажите ID только из ссылки реальной темы общего чата."
        )
        return
    key = parts[1].lower()
    try:
        thread_id = int(parts[2])
    except ValueError:
        await message.answer("ID темы должен быть положительным целым числом.")
        return
    if thread_id <= 0:
        await message.answer("ID темы должен быть положительным целым числом.")
        return
    chat_id = settings.general_chat_id
    if not chat_id:
        await message.answer("Общий чат не настроен. Привязка не изменена.")
        return

    try:
        chat = await bot.get_chat(chat_id)
        if not getattr(chat, "is_forum", False):
            await message.answer("Настроенный общий чат не является форумом. Привязка не изменена.")
            return
        me = await bot.get_me()
        member = await bot.get_chat_member(chat_id, me.id)
        status = getattr(member, "status", None)
        member_can_send = status in {"creator", "administrator", "member"} or (
            status == "restricted"
            and getattr(member, "is_member", False)
            and getattr(member, "can_send_messages", False)
        )
        if not member_can_send:
            await message.answer("У бота нет активного доступа к общему чату. Привязка не изменена.")
            return
    except TelegramAPIError:
        await message.answer("Не удалось проверить общий чат и присутствие бота. Привязка не изменена.")
        return

    try:
        value = await persist_general_topic_binding(
            session,
            chat_id=chat_id,
            key=key,
            thread_id=thread_id,
            actor_id=actor.id,
        )
        await session.commit()
    except ValueError as exc:
        await session.rollback()
        messages = {
            "unsupported_general_topic": "Эта тема не поддерживается для ручной привязки.",
            "invalid_chat": "Общий чат не настроен.",
            "invalid_thread_id": "Некорректный ID темы.",
            "topic_claim_missing": "Нет сохранённой заявки на создание темы. Команда не создаёт новые темы.",
            "topic_claim_not_reconcilable": "Запись темы не находится в состоянии «creating». Нужна отдельная сверка.",
            "topic_already_bound": "У темы уже есть другой действующий ID. Автоматическая замена запрещена.",
            "duplicate_thread": "Этот ID уже привязан к другой теме общего чата.",
        }
        await message.answer(messages.get(str(exc), "Привязка отклонена; настройки не изменены."))
        return

    title = {"literature": "Литература", "notifications": "Оповещения", "games": "Интерактив"}[key]
    await message.answer(
        f"✅ Ручная привязка сохранена: {title} · thread_id={value['thread_id']}.\n\n"
        "Используйте только ID из реальной ссылки темы именно этого общего чата. "
        "Bot API не позволяет проверить существование темы по одному ID.\n"
        "Команда не создаёт тему и не отправляет публичные сообщения."
        + ("\nПроверьте статус через /literature_admin." if key == "literature" else "")
    )


def _forwarded_chat(message: Message) -> Any | None:
    origin = message.forward_origin
    for attr in ("chat", "sender_chat"):
        chat = getattr(origin, attr, None)
        if chat is not None:
            return chat
    return getattr(message, "forward_from_chat", None)


async def _save_binding(
    *,
    session: AsyncSession,
    settings: Settings,
    user: User | None,
    setting_key: str,
    greeting_key: str | None,
    chat_id: int,
) -> None:
    setattr(settings, setting_key, chat_id)
    current = await session.scalar(select(AppSetting).where(AppSetting.key == setting_key))
    if current:
        current.value = str(chat_id)
        current.updated_by = user.id if user else None
    else:
        session.add(
            AppSetting(
                key=setting_key,
                value=str(chat_id),
                updated_by=user.id if user else None,
            )
        )
    if greeting_key:
        greeting = await session.scalar(
            select(ChatGreeting).where(ChatGreeting.chat_key == greeting_key)
        )
        if greeting:
            greeting.chat_id = chat_id
            greeting.updated_by = user.id if user else None
    await session.flush()


@router.message(AdminSettingsStates.chat_bind)
async def bind_chat_finish_stable(
    message: Message,
    user: User | None,
    settings: Settings,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
) -> None:
    if not await _guard(message, user, settings):
        return
    data = await state.get_data()
    key = data.get("bind_chat_key")
    binding = CHAT_BINDINGS.get(str(key))
    if binding is None:
        await state.clear()
        await message.answer("Не понял, какой чат нужно подключить. Откройте настройки и выберите чат заново")
        return

    chat = _forwarded_chat(message)
    if chat is None:
        await message.answer(
            "Telegram не передал ID чата в пересланном сообщении\n\n"
            "Самый надёжный способ: добавьте бота администратором в нужный чат или канал и напишите прямо там одну из команд:\n"
            "/bind general — общий чат\n"
            "/bind internal — внутренние связи\n"
            "/bind external — внешние связи\n"
            "/bind leaders — чат лидеров\n"
            "/bind channel — канал ЭРА\n\n"
            "Если хотите продолжить через пересылку, перешлите сообщение именно из канала/чата, а не сообщение от участника"
        )
        return

    setting_key, greeting_key, title = binding
    conflict = _binding_conflict(str(key), chat.id, settings)
    if conflict:
        await message.answer(conflict)
        return
    if key == "leaders":
        try:
            actual_chat = await bot.get_chat(chat.id)
            member = await bot.get_chat_member(chat.id, bot.id)
        except TelegramAPIError:
            await message.answer("Не удалось проверить права бота в чате лидеров. Повторите привязку позже.")
            return
        permission_error = _leaders_permission_error(actual_chat, member)
        if permission_error:
            await message.answer(permission_error)
            return
    await _save_binding(
        session=session,
        settings=settings,
        user=user,
        setting_key=setting_key,
        greeting_key=greeting_key,
        chat_id=chat.id,
    )
    await state.clear()
    await message.answer(
        f"Готово — {title} подключён к боту\nID: {chat.id}\n\nНастройка уже применяется без перезапуска"
    )
