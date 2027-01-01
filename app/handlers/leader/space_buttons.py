"""One tap under a leadership notice: take a request, accept a result, agree to a new date.

Only a plain «yes» lives in the chat. Every answer that needs words is given in the Mini App.
"""
from datetime import datetime

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import Task, User
from app.services import leader_space as space
from app.services.feature_flags import Feature, feature_enabled
from app.services.goals_2027 import roster
from app.services.goals_2027_plan import YEREVAN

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
