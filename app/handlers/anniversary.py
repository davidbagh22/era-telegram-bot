"""Private, opt-in anniversary RSVP, routed before generic onboarding."""
import csv
import io

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.config import Settings
from app.database.models import User
from app.keyboards.bot_shell import anniversary_inline_keyboard, has_leaders_entry, main_reply_keyboard
from app.services import anniversary_registration_service as rsvp
from app.services.authorization_service import is_full_admin
from app.services.media_leadership_service import is_media_chair
from app.services.notification_service import safe_answer_document
from app.utils.constants import ApplicationStatus, RegistrationStatus, Role

router = Router(name="anniversary")


class AnniversaryStates(StatesGroup):
    first_name = State()
    last_name = State()
    organization = State()
    confirm = State()


def keyboard(label: str, action: str):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label, callback_data=f"anniversary:{action}")]])


def blocked(user) -> bool:
    return user is not None and (user.is_blocked or user.is_archived)


def summary(data: dict) -> str:
    return f"Имя: {data['first_name']}\nФамилия: {data['last_name']}\nОрганизация: {data['organization']}"


def _approved_home_keyboard(user: User | None, settings: Settings | None, *, anniversary: bool = True):
    """Restore the approved participant's two-button persistent menu."""
    if user is None or settings is None:
        return None
    if getattr(user, "application_status", None) != ApplicationStatus.APPROVED:
        return None
    if getattr(user, "is_blocked", False) or getattr(user, "is_archived", False):
        return None
    return main_reply_keyboard(
        settings.effective_miniapp_url,
        leaders=has_leaders_entry(user),
        admin=user.role == Role.ADMIN or user.telegram_id in getattr(settings, "admin_ids", []),
        media_chair=is_media_chair(user, settings),
        anniversary=anniversary,
        anniversary_registered=True if anniversary else False,
    )


@router.message(StateFilter("*"), CommandStart(), F.chat.type == "private", F.text.regexp(r"^/start(?:@\w+)?\s+anniversary2026\s*$"))
async def entry(message: Message, state: FSMContext, session, user, settings: Settings | None = None):
    if blocked(user):
        await message.answer("Регистрация недоступна. Свяжитесь с организаторами.")
        return
    await state.clear()
    existing = await rsvp.get_registration(session, message.from_user.id)
    if existing:
        await _show_result(message, state, existing, user=user, settings=settings, session=session, fresh=False)
        return
    try:
        if await _check_existing_event(session, user, message.from_user.id):
            await _show_result(message, state, user=user, settings=settings, session=session, fresh=False)
            return
    except ValueError as exc:
        await message.answer(_registration_error(exc))
        return
    if rsvp.registration_open():
        if len(rsvp.profile_defaults(user)) == 3:
            await message.answer(f"{rsvp.DETAILS}\n\n{rsvp.CONSENT}",
                                 reply_markup=keyboard("Зарегистрироваться", "quick"), parse_mode=None)
        else:
            await message.answer(f"{rsvp.DETAILS}\n\nДля регистрации нужны имя, фамилия и организация. "
                                 "Если вы приходите лично, можно указать «Без организации».",
                                 reply_markup=keyboard("Зарегистрироваться на годовщину", "begin"), parse_mode=None)
    else:
        await message.answer("Регистрация на годовщину завершена.")


async def _start_form(message, state, defaults):
    await state.clear()
    await state.update_data(**defaults)
    if "first_name" not in defaults:
        await state.set_state(AnniversaryStates.first_name)
        await message.answer("Как вас зовут? Напишите имя.\nДля отмены — /cancel.")
    elif "last_name" not in defaults:
        await state.set_state(AnniversaryStates.last_name)
        await message.answer("Ваша фамилия?")
    else:
        await state.set_state(AnniversaryStates.organization)
        await message.answer("Какую организацию или учебное заведение вы представляете?\nЕсли приходите лично, напишите «Без организации».")


async def _check_existing_event(session, user, telegram_id):
    event = await rsvp.find_event(session)
    if event is None:
        return False
    return await rsvp.check_event_registration(session, event, telegram_id, user)


def _registration_error(exc):
    if str(exc) == "full":
        return "Свободных мест на годовщину больше нет."
    if str(exc) in {"event_not_found", "anniversary_registration_closed"}:
        return "Регистрация на годовщину закрыта."
    if str(exc) == "anniversary_cancel_closed":
        return "Отменить участие уже нельзя: мероприятие началось."
    if str(exc) == "anniversary_waitlisted":
        return "Вы в листе ожидания на годовщину."
    return str(exc)


async def _show_result(message, state, data=None, *, user=None, settings=None, session=None, fresh: bool = True):
    await state.clear()
    telegram_id = getattr(user, "telegram_id", None)
    if data is None and session is not None and telegram_id is not None:
        data = await rsvp.get_registration(session, telegram_id)
    if data is None and user is not None:
        defaults = rsvp.profile_defaults(user)
        if len(defaults) == 3:
            data = defaults
    if fresh and data is not None:
        headline = "Вы зарегистрированы на годовщину ЭРЫ!"
    elif data is not None:
        headline = "Вы уже в списке на годовщину!"
    else:
        headline = "Вы уже зарегистрированы!"
    details = f"\n\n{summary(data)}\n\nДо встречи!" if data else ""
    featured = bool(session is not None and await rsvp.featured_event(session))
    markup = _approved_home_keyboard(user, settings, anniversary=featured)
    await message.answer(f"{headline}\n\n{rsvp.DETAILS}{details}", parse_mode=None, reply_markup=markup)
    can_cancel = bool(
        data and data.get("telegram_id") == telegram_id
        and data.get("status", "active") != "cancelled"
    )
    ticket_rows = [list(row) for row in anniversary_inline_keyboard(True).inline_keyboard]
    if can_cancel:
        ticket_rows.insert(0, [InlineKeyboardButton(
            text="❌ Отменить участие", callback_data="anniversary:cancel",
        )])
    await message.answer(
        "Управление записью:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=ticket_rows),
        parse_mode=None,
    )


@router.message(StateFilter("*"), F.chat.type == "private", F.text.in_({rsvp.MENU_BUTTON, rsvp.MENU_TICKET_BUTTON}))
async def menu_registration(message: Message, state: FSMContext, session, user, settings: Settings | None = None):
    await _menu_registration(
        message, message.from_user.id, state, session, user, settings,
        allow_auto_register=message.text != rsvp.MENU_TICKET_BUTTON,
    )


@router.callback_query(StateFilter("*"), F.message.chat.type == "private", F.data == "anniversary:menu")
async def menu_registration_inline(call: CallbackQuery, state: FSMContext, session, user, settings: Settings | None = None):
    await call.answer()
    is_ticket = bool(
        call.message.reply_markup
        and any(
            button.text == rsvp.MENU_TICKET_BUTTON
            for row in call.message.reply_markup.inline_keyboard
            for button in row
        )
    )
    await _menu_registration(
        call.message, call.from_user.id, state, session, user, settings,
        allow_auto_register=not is_ticket,
    )


async def _menu_registration(
    message: Message, telegram_id: int, state: FSMContext, session, user, settings: Settings | None,
    *, allow_auto_register: bool = True,
):
    if blocked(user):
        await message.answer("Регистрация недоступна.")
        return
    event = await rsvp.featured_event(session)
    if event is None:
        await message.answer("Регистрация на годовщину недоступна.")
        return
    defaults = rsvp.profile_defaults(user)
    try:
        if await rsvp.check_event_registration(session, event, telegram_id, user):
            await _show_result(message, state, user=user, settings=settings, session=session, fresh=False)
        elif len(defaults) == 3 and allow_auto_register:
            await _show_result(
                message, state, await rsvp.register(session, telegram_id, defaults),
                user=user, settings=settings, session=session, fresh=True,
            )
        elif len(defaults) == 3:
            await message.answer(
                "Ваша предыдущая запись отменена. Если хотите прийти, зарегистрируйтесь повторно.",
                reply_markup=anniversary_inline_keyboard(False), parse_mode=None,
            )
        else:
            await _start_form(message, state, defaults)
    except ValueError as exc:
        await message.answer(_registration_error(exc), parse_mode=None)


@router.callback_query(StateFilter("*"), F.message.chat.type == "private", F.data.in_({"anniversary:begin", "anniversary:quick"}))
async def begin(call: CallbackQuery, state: FSMContext, session, user, settings: Settings | None = None):
    if blocked(user) or not rsvp.registration_open():
        await call.answer("Регистрация недоступна.", show_alert=True)
        return
    try:
        already_registered = (
            await rsvp.get_registration(session, call.from_user.id)
            or await _check_existing_event(session, user, call.from_user.id)
        )
    except ValueError as exc:
        await call.answer(_registration_error(exc), show_alert=True)
        return
    if already_registered:
        await call.answer("Вы уже зарегистрированы!", show_alert=True)
        return
    defaults = rsvp.profile_defaults(user)
    await call.answer()
    if len(defaults) == 3:
        if call.data == "anniversary:quick":
            try:
                data = await rsvp.register(session, call.from_user.id, defaults)
            except ValueError as exc:
                await call.message.answer(str(exc), parse_mode=None)
                return
            await _show_result(call.message, state, data, user=user, settings=settings, session=session, fresh=True)
        else:
            await state.clear()
            await state.update_data(**defaults)
            await state.set_state(AnniversaryStates.confirm)
            await _send_confirmation(call.message, defaults)
    else:
        await _start_form(call.message, state, defaults)


async def _send_confirmation(message, data):
    await message.answer(f"Проверьте данные:\n\n{summary(data)}\n\n"
                         f"{rsvp.CONSENT}\nДля отмены — /cancel.",
                         reply_markup=keyboard("Зарегистрироваться", "save"), parse_mode=None)


@router.message(StateFilter(AnniversaryStates.first_name, AnniversaryStates.last_name, AnniversaryStates.organization), F.chat.type == "private", ~F.text.startswith("/"), ~F.text.in_({"Отмена", "отмена", "❌ Отмена", "Отменить", "отменить"}))
async def field(message: Message, state: FSMContext, user):
    if blocked(user) or not rsvp.registration_open():
        await state.clear()
        await message.answer("Регистрация недоступна.")
        return
    current = await state.get_state()
    is_org = current == AnniversaryStates.organization.state
    try:
        value = rsvp.clean_field(message.text, name=not is_org)
    except ValueError as exc:
        await message.answer(str(exc))
        return
    key = current.rsplit(":", 1)[1]
    await state.update_data(**{key: value})
    data = await state.get_data()
    if "last_name" not in data:
        await state.set_state(AnniversaryStates.last_name)
        await message.answer("Ваша фамилия?")
    elif "organization" not in data:
        await state.set_state(AnniversaryStates.organization)
        await message.answer("Какую организацию или учебное заведение вы представляете?\nЕсли приходите лично, напишите «Без организации».")
    else:
        await state.set_state(AnniversaryStates.confirm)
        await _send_confirmation(message, data)


@router.callback_query(AnniversaryStates.confirm, F.message.chat.type == "private", F.data == "anniversary:save")
async def save(call: CallbackQuery, state: FSMContext, session, user, settings: Settings | None = None):
    if blocked(user):
        await call.answer("Регистрация недоступна.", show_alert=True)
        return
    await call.answer()
    try:
        if await _check_existing_event(session, user, call.from_user.id):
            await _show_result(call.message, state, user=user, settings=settings, session=session, fresh=False)
            return
        data = await rsvp.register(session, call.from_user.id, await state.get_data())
    except ValueError as exc:
        await call.message.answer(_registration_error(exc), parse_mode=None)
        return
    await _show_result(call.message, state, data, user=user, settings=settings, session=session, fresh=True)


@router.callback_query(F.message.chat.type == "private", F.data == "anniversary:save")
async def expired_confirmation(call: CallbackQuery, session, user):
    if not blocked(user):
        legacy_status = await rsvp.legacy_registration_status(session, await rsvp.find_event(session), user)
        if await rsvp.get_registration(session, call.from_user.id) or legacy_status in rsvp.ACTIVE_REGISTRATION_STATUSES:
            await call.answer("Вы уже зарегистрированы!", show_alert=True)
            return
        if legacy_status == RegistrationStatus.WAITLIST:
            await call.answer("Вы в листе ожидания на годовщину.", show_alert=True)
            return
    await call.answer("Откройте приглашение заново, чтобы проверить регистрацию.", show_alert=True)


def csv_cell(value) -> str:
    text = str(value)
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def cancel_confirmation_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Да, отменить участие", callback_data="anniversary:cancel_confirm")],
        [InlineKeyboardButton(text="Нет, оставить запись", callback_data="anniversary:cancel_keep")],
    ])


@router.callback_query(StateFilter("*"), F.message.chat.type == "private", F.data == "anniversary:cancel")
async def cancel_prompt(call: CallbackQuery, session, user):
    if blocked(user):
        await call.answer("Отмена недоступна.", show_alert=True)
        return
    if await rsvp.get_registration(session, call.from_user.id) is None:
        await call.answer("Активная гостевая запись не найдена.", show_alert=True)
        return
    if rsvp.event_has_started():
        await call.answer("Отменить участие уже нельзя: мероприятие началось.", show_alert=True)
        return
    await call.answer()
    await call.message.answer(
        "Подтвердите отмену регистрации. После подтверждения место освободится для другого гостя.",
        reply_markup=cancel_confirmation_keyboard(), parse_mode=None,
    )


@router.callback_query(StateFilter("*"), F.message.chat.type == "private", F.data == "anniversary:cancel_confirm")
async def cancel_confirm(call: CallbackQuery, session, user):
    if blocked(user):
        await call.answer("Отмена недоступна.", show_alert=True)
        return
    try:
        cancelled = await rsvp.cancel_registration(session, call.from_user.id)
    except ValueError as exc:
        await call.answer(_registration_error(exc), show_alert=True)
        return
    if cancelled is None:
        await call.answer("Активная запись не найдена или уже отменена.", show_alert=True)
        return
    await call.answer("Запись отменена. Место освобождено.")
    markup = anniversary_inline_keyboard(False) if rsvp.registration_open() else None
    await call.message.edit_text(
        "Вы отменили регистрацию. Место освобождено.",
        reply_markup=markup,
    )


@router.callback_query(StateFilter("*"), F.message.chat.type == "private", F.data == "anniversary:cancel_keep")
async def cancel_keep(call: CallbackQuery):
    await call.answer("Запись сохранена.")
    await call.message.edit_text("Регистрация остаётся активной.")


@router.message(Command("anniversary_guests"), F.chat.type == "private")
async def export_guests(message: Message, session, user, settings):
    if not is_full_admin(user, settings, message.from_user.id):
        await message.answer("Список гостей доступен только администратору.")
        return
    values = await rsvp.roster(session)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Имя", "Фамилия", "Организация", "Telegram ID", "Дата регистрации"])
    for row in values:
        writer.writerow([csv_cell(row.get(key, "")) for key in ("first_name", "last_name", "organization", "telegram_id", "registered_at")])
    await safe_answer_document(message, BufferedInputFile(output.getvalue().encode("utf-8-sig"), filename="ERA_anniversary_2026_guests.csv"),
                                  caption=f"Зарегистрировано гостей: {len(values)}")
