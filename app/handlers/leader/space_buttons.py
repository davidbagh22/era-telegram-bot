"""Answers under a leadership notice: one tap for a plain «yes», one message for a result or a question."""
from datetime import datetime

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import Task, User
from app.keyboards.bot_shell import LEGACY_REPLY_BUTTON_TEXTS
from app.services import leader_space as space
from app.services.feature_flags import Feature, feature_enabled
from app.services.goals_2027 import roster
from app.services.goals_2027_plan import YEREVAN
from app.states.task import SpaceReplyStates
from app.utils.constants import TaskStatus

router = Router(name="leader_space_buttons")

DONE = {"accept": "Вы взяли запрос в работу", "approve": "Результат принят", "move_yes": "Новый срок согласован"}
CHANGED = "Задание уже изменилось. Откройте его, чтобы увидеть свежие данные."


@router.callback_query(F.data.regexp(r"^space:(accept|approve|move_yes):\d{1,9}:\d{1,6}$"))
async def quick_yes(call: CallbackQuery, user: User | None, session: AsyncSession, settings: Settings) -> None:
    _, action, task_id, step = call.data.split(":")
    now = datetime.now(YEREVAN)
    people = {}
    if user and not user.is_blocked and feature_enabled(settings, Feature.GOALS_2027, user.telegram_id):
        people = await roster(session, settings, now.date())
    if not user or user.id not in people:
        await call.answer("Это действие доступно действующему руководителю.", show_alert=True)
        return
    # Lock first: two taps, or a tap and the Mini App, are decided one after the other.
    task = await session.scalar(select(Task).where(Task.id == int(task_id), space.UNIT.is_not(None)).with_for_update()
                                .execution_options(populate_existing=True))
    if task is None or int(space.scope(task).get("step", 0)) != int(step):
        await call.answer(CHANGED, show_alert=True)
        return
    # A file or text sent through «Задания» is not in this message: it has to be seen before it is accepted.
    if action == "approve" and await space.pending_submission(session, task):
        await call.answer(CHANGED, show_alert=True)
        return
    try:
        await space.act(session, task.id, action, user, people, now)
    except (space.SpaceDenied, space.SpaceError):
        await call.answer(CHANGED, show_alert=True)
        return
    await session.commit()
    await call.answer(DONE[action])
    # The decision is saved. The card only loses the button that was used.
    markup = getattr(call.message, "reply_markup", None)
    if markup:
        markup = markup.model_copy(update={"inline_keyboard": [
            row for row in markup.inline_keyboard if not any(b.callback_data == call.data for b in row)]})
        try:
            await call.message.edit_reply_markup(reply_markup=markup)
            await call.message.reply(f"✓ {DONE[action]}")
        except TelegramAPIError:
            pass


LIMIT = 2000
CLOSED = "Сейчас ответить нельзя: задание закрыто, уже на проверке или передано другому."
ACTION = {"done": "done", "say": "comment"}
CANCEL = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Не сейчас", callback_data="space:stop")]])


async def answerable(session: AsyncSession, settings: Settings, user: User | None, task_id: int, action: str):
    """The task and the current roster, if this person may answer now. People outside the roster answer their own task."""
    if not user or user.is_blocked or user.is_archived or settings.feature_goals_2027 == "OFF":
        return None, {}
    people = await roster(session, settings, datetime.now(YEREVAN).date())
    task = await session.scalar(select(Task).where(Task.id == task_id, space.UNIT.is_not(None)))
    allowed = task and space.visible(task, user.id, people) and action in space.actions(task, user.id, people)
    return (task if allowed else None), people


@router.callback_query(F.data.regexp(r"^space:(done|say):\d{1,9}$"))
async def start_reply(call: CallbackQuery, user: User | None, session: AsyncSession, settings: Settings,
                      state: FSMContext) -> None:
    _, kind, task_id = call.data.split(":")
    task, _ = await answerable(session, settings, user, int(task_id), ACTION[kind])
    if task is None or call.message is None:
        await call.answer(CLOSED, show_alert=True)
        return
    await state.set_state(SpaceReplyStates.text)
    await state.set_data({"task_id": task.id, "action": ACTION[kind]})
    await call.answer()
    await call.message.answer(
        f"{task.title}\n\n" + ("Напишите одним сообщением, что сделано. Можно добавить ссылку на результат."
                               if kind == "done" else "Напишите одним сообщением, что передать."),
        reply_markup=CANCEL, parse_mode=None)


@router.callback_query(F.data == "space:stop")
async def stop_reply(call: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() == SpaceReplyStates.text.state:
        await state.clear()
    await call.answer("Хорошо, ответите позже")
    try:
        await call.message.delete()
    except (TelegramAPIError, AttributeError):
        pass


def navigation(message: Message) -> bool:
    """A command or an old menu button means the person went elsewhere: it is never somebody's result."""
    return (message.text or "").startswith("/") or message.text in LEGACY_REPLY_BUTTON_TEXTS


@router.message(StateFilter(SpaceReplyStates.text), F.chat.type == "private", navigation)
async def leave_reply(message: Message, state: FSMContext) -> None:
    await state.clear()
    raise SkipHandler


@router.message(StateFilter(SpaceReplyStates.text), F.chat.type == "private", lambda m: not navigation(m))
async def send_reply(message: Message, user: User | None, session: AsyncSession, settings: Settings,
                     state: FSMContext) -> None:
    text = (message.text or "").strip()
    if not text:
        await message.answer("Здесь принимаю только текст. Файл или фото загрузите, например, в облако "
                             "и пришлите ссылку.", reply_markup=CANCEL)
        return
    if len(text) > LIMIT:
        await message.answer(f"Слишком длинно: {len(text)} знаков, можно до {LIMIT}. Сократите, пожалуйста.",
                             reply_markup=CANCEL)
        return
    data = await state.get_data()
    await state.clear()
    task, people = await answerable(session, settings, user, int(data["task_id"]), data["action"])
    if task is None:
        await message.answer(CLOSED)
        return
    try:
        task = await space.act(session, task.id, data["action"], user, people, datetime.now(YEREVAN), text=text)
    except (space.SpaceDenied, space.SpaceError) as exc:
        await session.rollback()
        await message.answer(str(exc))
        return
    await session.commit()
    await message.answer("✓ Сообщение отправлено" if data["action"] == "comment" else
                         "✓ Результат отправлен на проверку" if task.status == TaskStatus.REVIEW else "✓ Готово, задание закрыто")
