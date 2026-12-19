"""Private, chair-only setup for the two new ERA departments."""
import secrets
from html import escape
from time import time

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
    KeyboardButtonRequestChat, Message, ReplyKeyboardMarkup,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.goals_2027_models import DepartmentChat
from app.database.models import Department, User
from app.keyboards.bot_shell import main_reply_keyboard
from app.services import department_chats as chats
from app.services.audit_service import audit

router = Router(name="era_department_picker")
SLOT = "era_private_group_request"
EXPIRED = "Выбор устарел. Откройте /era_chats заново."
CANCEL = "Закрыть выбор группы"


def permitted(event, user, settings):
    msg = event.message if isinstance(event, CallbackQuery) else event
    return bool(isinstance(msg, Message) and msg.chat.type == "private" and event.from_user and user
                and msg.chat.id == event.from_user.id == user.telegram_id
                and not settings.dev_auth_enabled and chats.authorized(user, settings))


async def remember(state, user, **details):
    # Only our own slot. Do not reset a registration, report or another wizard.
    await state.update_data(**{SLOT: dict(details, uid=user.id, until=time() + 600)})


async def current(state, user):
    pending = (await state.get_data()).get(SLOT) or {}
    if pending.get("uid") != user.id or time() >= pending.get("until", 0):
        return {}
    return pending


async def finish(msg, settings, text):
    await msg.answer(text, reply_markup=main_reply_keyboard(settings.effective_miniapp_url))


@router.message(Command("era_chats"), F.chat.type == "private", StateFilter(None))
@router.message(CommandStart(deep_link=True, magic=F.args == "era_chats"), F.chat.type == "private", StateFilter(None))
async def choose(message: Message, user: User | None, settings: Settings, state: FSMContext):
    if not permitted(message, user, settings):
        return
    start = secrets.randbelow(2**31 - len(chats.PRIVATE_TEAMS)) + 1
    choices = {str(start + i): name for i, name in enumerate(chats.PRIVATE_TEAMS)}
    await remember(state, user, choices=choices)
    keyboard = [[KeyboardButton(text=name, request_chat=KeyboardButtonRequestChat(
        request_id=int(key), chat_is_channel=False, chat_is_forum=False,
        chat_has_username=False, chat_is_created=True, bot_is_member=True,
    ))] for key, name in choices.items()]
    keyboard.append([KeyboardButton(text=CANCEL)])
    await message.answer(
        "Выберите департамент, затем созданную вами закрытую группу без тем. "
        "Бот уже должен быть в группе. В неё ничего не отправится. "
        "Для второй группы повторите /era_chats.",
        reply_markup=ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True, one_time_keyboard=True),
    )


@router.message(F.chat.type == "private", F.text == CANCEL, StateFilter(None))
async def cancel(message: Message, user: User | None, settings: Settings, state: FSMContext):
    if not permitted(message, user, settings):
        return
    await state.update_data(**{SLOT: None})
    await finish(message, settings, "Выбор закрыт.")


async def find_department(session, name):
    rows = await session.execute(select(Department.id, Department.name))
    matches = [did for did, title in rows if chats.team_name(name) == chats.team_name(title)]
    if len(matches) > 1:
        raise chats.BindingError("ambiguous_department")
    return matches[0] if matches else None


async def verify_selection(bot, settings, cid, name):
    if name not in chats.PRIVATE_TEAMS or cid >= 0 or cid in settings.chat_ids:
        raise chats.BindingError("org_chat_reserved")
    _, title = await chats.verify(bot, cid, settings)
    if chats.team_name(title) != chats.team_name(name):
        raise chats.BindingError("team_mismatch")
    return title


@router.message(F.chat.type == "private", F.chat_shared, StateFilter(None))
async def preview(message: Message, user: User | None, settings: Settings, state: FSMContext, session: AsyncSession):
    if not permitted(message, user, settings):
        return
    pending = await current(state, user)
    shared = message.chat_shared
    name = pending.get("choices", {}).get(str(shared.request_id))
    if not name:
        await finish(message, settings, EXPIRED)
        return
    await state.update_data(**{SLOT: None})
    try:
        title = await verify_selection(message.bot, settings, shared.chat_id, name)
        did = await find_department(session, name)
        if did and await session.get(DepartmentChat, did):
            await finish(message, settings, "У департамента уже есть чат. Проверьте его в «Чатах департаментов».")
            return
    except chats.BindingError as exc:
        reason = {
            "org_chat_reserved": "Совет и служебные группы исключены из рассылки департаментов.",
            "team_mismatch": f"Выберите группу «{name}». Проверьте её название.",
            "ambiguous_department": "Найдено несколько похожих департаментов. Сверьте структуру.",
        }.get(str(exc), "Проверьте доступ бота и выберите закрытую группу без тем.")
        await finish(message, settings, reason + " Повторите /era_chats.")
        return
    token = secrets.token_hex(10)
    await remember(state, user, name=name, cid=shared.chat_id, title=title, did=did, token=token)
    label = "Привязать на паузе" if did else "Создать департамент и привязать"
    note = "" if did else "После подтверждения новый департамент появится в структуре ЭРА.\n"
    await message.answer(
        f"Департамент — {name}\nГруппа — {escape(title)} ({shared.chat_id})\n{note}"
        "Участники и назначения не изменятся. Отправка останется на паузе.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=f"dept27:yes:{token}")],
            [InlineKeyboardButton(text="Отмена", callback_data=f"dept27:no:{token}")],
        ]),
    )


async def save_selection(session, bot, settings, actor, pending):
    name, cid = pending["name"], pending["cid"]
    if await verify_selection(bot, settings, cid, name) != pending["title"]:
        raise chats.BindingError("binding_changed")
    # A failed chat binding must not leave an empty department behind.
    async with session.begin_nested():
        did = await find_department(session, name)
        if did != pending["did"] or (did and await session.get(DepartmentChat, did)):
            raise chats.BindingError("binding_changed")
        if not did:
            row = Department(name=name)
            session.add(row)
            await session.flush()
            did = row.id
            await audit(session, actor_id=actor.id, action="department.created_for_chat",
                        entity_type="department", entity_id=did)
        bound = await chats.bind(session, actor, settings, did, cid, pending["title"])
        if bound.enabled or bound.bound_by != actor.id:
            raise chats.BindingError("binding_changed")


@router.callback_query(F.data.startswith("dept27:"), StateFilter(None))
async def confirm(callback: CallbackQuery, user: User | None, settings: Settings,
                  state: FSMContext, session: AsyncSession):
    if not permitted(callback, user, settings):
        await callback.answer("Нет доступа.")
        return
    pending = await current(state, user)
    action, _, token = callback.data.partition(":")[2].partition(":")
    if not token or pending.get("token") != token or action not in ("yes", "no"):
        await callback.answer(EXPIRED)
        return
    await callback.answer()
    await state.update_data(**{SLOT: None})
    status = "Привязка отменена."
    if action == "yes":
        try:
            await save_selection(session, callback.bot, settings, user, pending)
            await session.commit()
            status = (f"Группа «{pending['name']}» привязана. Отправка на паузе. "
                      "Проверьте результат в «Чатах департаментов». Для второй группы — /era_chats.")
        except chats.BindingError:
            # The savepoint already undid our edits. Keep the middleware's transaction intact.
            status = "Группа или доступ изменились. Сверьте список групп и повторите /era_chats."
        except IntegrityError:
            await session.rollback()
            status = "Запись уже изменилась. Проверьте список групп и повторите /era_chats."
    await finish(callback.message, settings, status)
