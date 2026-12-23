"""What a person receives after their role changes (bot and Mini App paths)."""
from __future__ import annotations

from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import User
from app.keyboards.participant import main_inline_keyboard
from app.services.chat_access_service import sync_user_chat_access
from app.services.notification_service import safe_send
from app.utils.constants import PRIVILEGED_ROLES, ROLE_LABELS, Role

ADMIN_GUIDE = """📖 Как это делать
Всё находится в разделе «Управление»: в приложении ЭРА или в меню бота.
✅ Принять заявку: «Люди» → «Заявки» → откройте анкету → «Одобрить» (или «Отклонить» с комментарием).
📅 Создать событие: «События» → «＋ Создать», заполните название, дату, место и фото, затем опубликуйте.
🔢 Отметить, кто пришёл: на событии покажите участникам код из карточки события. Они вводят его в боте, и посещение засчитывается само.
📣 Сделать рассылку: «Рассылки» → выберите «Личные сообщения» или «В чат», кому, напишите текст → «Проверить и отправить».
🎯 Дать задачу: «Команда» → «＋ Дать задачу», выберите человека, срок и баллы.
📊 Начинайте день с «Аналитики»: сверху блок «Нужно внимание», там всё, что ждёт решения."""


def role_change_messages(target: User, new_role: Role, settings: Settings) -> list[str]:
    supervised = {int(v) for v in (getattr(settings, "owner_supervised_admin_telegram_ids", None) or [])}
    # The long welcome is only for supervised admins (its oversight line is true only for them).
    if new_role != Role.ADMIN or target.telegram_id is None or int(target.telegram_id) not in supervised:
        return [
            f"Ваша роль в ЭРА обновлена: {ROLE_LABELS.get(new_role, new_role.value)}\n\n"
            "Новые возможности уже доступны в меню"
        ]
    name = (target.first_name or "").strip()
    welcome = (
        f"✨ {name + ', з' if name else 'З'}дравствуйте!\n\n"
        "Теперь вы администратор ЭРА. Вот что вам доступно:\n\n"
        "👥 Люди: заявки на вступление и участники. О новых заявках бот напишет вам сам.\n"
        "📅 События: создать мероприятие и подтвердить, кто пришёл. После события бот сам отправит "
        "сертификаты всем, чьё посещение подтверждено.\n"
        "📣 Рассылки: написать участникам или в чаты.\n"
        "🎯 Команда: задачи, должности и департаменты.\n"
        "📊 Аналитика: главные цифры и то, что требует внимания.\n\n"
        "Председатель получает уведомления о ваших действиях в админке, так вам проще работать вместе.\n\n"
        "Спасибо, что вы с нами! 🤍"
    )
    return [welcome, ADMIN_GUIDE]


async def announce_role_change(
    bot: Bot, settings: Settings, session: AsyncSession, target: User, new_role: Role
) -> None:
    await sync_user_chat_access(bot, settings, session, target)
    messages = role_change_messages(target, new_role, settings)
    keyboard = main_inline_keyboard(
        privileged=new_role in PRIVILEGED_ROLES,
        admin=new_role == Role.ADMIN,
        miniapp_url=settings.effective_miniapp_url,
    )
    for index, text in enumerate(messages):
        await safe_send(bot, target.telegram_id, text, keyboard if index == len(messages) - 1 else None)
