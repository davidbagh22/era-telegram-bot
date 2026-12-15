from uuid import uuid4

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.keyboards.common import main_menu_button_keyboard
from app.database.models import User
from app.services.points_service import add_points, total_points
from app.states.point_transfer import PointTransferStates
from app.utils.constants import ApplicationStatus

router = Router(name="point_transfer")


def ok(user: User | None) -> bool:
    return bool(user and user.application_status == ApplicationStatus.APPROVED and not user.is_blocked and not user.is_archived)


def keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Подтвердить", callback_data="points:transfer:confirm")], [InlineKeyboardButton(text="Отмена", callback_data="points:transfer:cancel")]])


async def find_user(session: AsyncSession, value: str) -> User | None:
    clean = (value or "").strip().removeprefix("@")
    if clean.isdigit():
        return await session.scalar(select(User).where(or_(User.telegram_id == int(clean), User.id == int(clean))))
    return await session.scalar(select(User).where(User.username == clean))


@router.message(Command("give_points"))
@router.callback_query(F.data == "points:transfer:start")
async def start(event: Message | CallbackQuery, user: User | None, state: FSMContext) -> None:
    message = event.message if isinstance(event, CallbackQuery) else event
    if isinstance(event, CallbackQuery):
        await event.answer()
    if not ok(user):
        return
    await state.set_state(PointTransferStates.recipient)
    await message.answer("Кому передать баллы? Отправьте username участника: @username")


@router.message(PointTransferStates.recipient)
async def recipient(message: Message, user: User | None, session: AsyncSession, state: FSMContext) -> None:
    if not ok(user):
        return
    target = await find_user(session, message.text or "")
    if target is None or not ok(target) or target.id == user.id:
        await message.answer("Участник не найден или недоступен для передачи баллов.")
        return
    await state.update_data(recipient_id=target.id, recipient_name=f"{target.first_name} {target.last_name or ''}".strip())
    await state.set_state(PointTransferStates.amount)
    await message.answer("Сколько баллов передать? Укажите целое число.")


@router.message(PointTransferStates.amount)
async def amount(message: Message, user: User | None, session: AsyncSession, state: FSMContext) -> None:
    if not ok(user):
        return
    try:
        value = int((message.text or "").strip())
    except ValueError:
        await message.answer("Введите целое число.")
        return
    if value <= 0 or value > 300:
        await message.answer("Можно передать от 1 до 300 баллов за одну операцию.")
        return
    balance = await total_points(session, user.id)
    if value > balance:
        await message.answer(f"Недостаточно баллов. Ваш баланс: {balance}.")
        return
    data = await state.get_data()
    await state.update_data(amount=value, transfer_id=str(uuid4()))
    await state.set_state(PointTransferStates.confirm)
    await message.answer(f"Подтвердите передачу: {value} баллов участнику {data['recipient_name']}.", reply_markup=keyboard())


@router.callback_query(PointTransferStates.confirm, F.data == "points:transfer:confirm")
async def confirm(call: CallbackQuery, user: User | None, session: AsyncSession, state: FSMContext) -> None:
    await call.answer()
    if not ok(user):
        return
    data = await state.get_data()
    value = int(data.get("amount", 0))
    target = await session.get(User, int(data.get("recipient_id", 0)))
    if target is None or not ok(target) or target.id == user.id or value <= 0 or value > await total_points(session, user.id):
        await state.clear()
        await call.message.answer("Передача отменена: данные устарели.")
        return
    transfer_id = str(data.get("transfer_id"))
    await add_points(
        session,
        user_id=user.id,
        points=-value,
        reason=f"Передача баллов участнику {target.first_name}",
        approved_by=user.id,
        source_type="point_transfer",
        source_id=target.id,
        idempotency_key=f"point_transfer:{transfer_id}:debit",
    )
    await add_points(
        session,
        user_id=target.id,
        points=value,
        reason=f"Получено от {user.first_name}",
        approved_by=user.id,
        source_type="point_transfer",
        source_id=user.id,
        idempotency_key=f"point_transfer:{transfer_id}:credit",
    )
    await session.flush()
    await state.clear()
    await call.message.answer("Баллы переданы ✅", reply_markup=main_menu_button_keyboard())


@router.callback_query(F.data == "points:transfer:cancel")
async def cancel(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    await state.clear()
    await call.message.answer("Передача отменена.", reply_markup=main_menu_button_keyboard())
