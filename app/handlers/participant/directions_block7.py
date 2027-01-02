from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import Department, User, UserDepartment
from app.services.audit_service import audit
from app.utils import texts
from app.utils.constants import ApplicationStatus, CURRENT_DEPARTMENTS

router = Router(name="participant_directions_block7")

FORMER_INTERNAL = "Внутренние связи"


def in_former_internal(user: User | None) -> bool:
    """The old internal chat stays open to those who already belong to it."""
    return bool(user) and any(item.department.name == FORMER_INTERNAL for item in user.departments)


def _chat_url(settings: Settings, key: str, department: Department | None = None) -> str | None:
    if department and department.chat_url:
        return department.chat_url
    if key == "external":
        return settings.external_department_chat_url
    return None


async def _guard(call: CallbackQuery, user: User | None) -> bool:
    await call.answer()
    if user is None or user.application_status != ApplicationStatus.APPROVED:
        await call.message.answer(texts.APPLICATION_PENDING)
        return False
    if user.is_blocked or user.is_archived:
        await call.message.answer(texts.BLOCKED)
        return False
    return True


def _selected_text(user: User) -> str:
    return "Ваш департамент: " + (", ".join(item.department.name for item in user.departments) or "пока не выбран")


def _menu_keyboard(user: User, settings: Settings) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=name, callback_data=f"department:view:{key}")]
            for key, name in CURRENT_DEPARTMENTS.items()]
    if settings.internal_department_chat_url and in_former_internal(user):
        rows.append([InlineKeyboardButton(text="💬 Чат внутренних связей", url=settings.internal_department_chat_url)])
    if settings.external_department_chat_url:
        rows.append([InlineKeyboardButton(text="💬 Чат внешних связей", url=settings.external_department_chat_url)])
    rows.append([InlineKeyboardButton(text="← Мои данные", callback_data="cabinet:profile")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _show_menu(call: CallbackQuery, user: User, settings: Settings, note: str = "") -> None:
    await call.message.answer(
        f"{note}🏛 Департаменты\n\n"
        f"{_selected_text(user)}\n\n"
        "Выберите, что Вам ближе. Можно быть в нескольких департаментах",
        reply_markup=_menu_keyboard(user, settings),
    )


@router.callback_query(F.data.in_({"cabinet:departments", "departments:menu"}))
async def departments_menu(call: CallbackQuery, user: User | None, settings: Settings) -> None:
    if await _guard(call, user):
        await _show_menu(call, user, settings)


@router.callback_query(F.data.startswith("department:view:")
                       | F.data.startswith("department:choose:")
                       | F.data.startswith("department:select_direction:"))
async def department_view(
    call: CallbackQuery,
    user: User | None,
    settings: Settings,
    session: AsyncSession,
) -> None:
    if not await _guard(call, user):
        return
    _, action, key = call.data.split(":", 2)
    name = CURRENT_DEPARTMENTS.get(key)
    if name is None:
        # Buttons in messages sent before the structure changed.
        await _show_menu(call, user, settings, "Структура ЭРА обновилась.\n\n")
        return
    department = await session.scalar(select(Department).where(Department.name == name))
    if not department:
        await call.message.answer("Департамент пока не найден в базе. Сообщите администратору ЭРА")
        return
    joined = await session.scalar(select(UserDepartment.id).where(
        UserDepartment.user_id == user.id, UserDepartment.department_id == department.id)) is not None
    if action == "choose" and not joined:
        session.add(UserDepartment(user_id=user.id, department_id=department.id, status="interested"))
        await session.flush()
        await audit(
            session,
            actor_id=user.id,
            action="user.department_selected",
            entity_type="department",
            entity_id=department.id,
            new_value={"department_id": department.id},
        )
        joined = True
    rows = []
    if not joined:
        rows.append([InlineKeyboardButton(text="✅ Выбрать этот департамент",
                                          callback_data=f"department:choose:{key}")])
    chat_url = _chat_url(settings, key, department)
    if chat_url:
        rows.append([InlineKeyboardButton(text="💬 Перейти в чат департамента", url=chat_url)])
    rows.extend([
        [InlineKeyboardButton(text="📌 Все департаменты", callback_data="cabinet:departments")],
        [InlineKeyboardButton(text="← Мои данные", callback_data="cabinet:profile")],
    ])
    if action == "choose":
        text = f"Готово ✅\n\nВы в департаменте «{name}». Выбор сохранён в профиле"
    else:
        text = f"{name}\n\n{department.description or 'Здесь можно включиться в работу ЭРА'}"
        if joined:
            text += "\n\nВы уже выбрали этот департамент"
    await call.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


# department:chats has one canonical owner in departments.py.
