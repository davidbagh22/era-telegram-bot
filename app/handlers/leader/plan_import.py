"""The chair sends the half-year plan as a file, sees who gets what, and only then loads it with one button."""
from datetime import datetime
from zipfile import BadZipFile

from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Document, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import User
from app.services.goals_2027 import roster
from app.services.goals_2027_plan import YEREVAN
from app.services.plan_import_2027 import PlanError, Row, load_plan, preview, read_plan

router = Router(name="leader_plan_import")

PLAN = "h1-2027"
NAME = r"(?i)^ERA-tasks-H1-2027.*\.xlsx$"
MAX_FILE = 1024 * 1024


async def rows_of(bot: Bot, document: Document, now: datetime) -> list[Row]:
    if (document.file_size or 0) > MAX_FILE:
        raise PlanError("Файл слишком большой для плана.")
    try:
        return read_plan(await bot.download(document), now)
    except TelegramAPIError as exc:
        raise PlanError("Telegram не отдал файл. Пришлите его ещё раз.") from exc
    except (BadZipFile, KeyError, ValueError) as exc:
        if isinstance(exc, PlanError):
            raise
        raise PlanError("Не получилось прочитать таблицу. Нужен файл .xlsx с листом «Задачи».") from exc


@router.message(F.document.file_name.regexp(NAME))
async def show_plan(message: Message, user: User | None, session: AsyncSession, settings: Settings, bot: Bot) -> None:
    if not user or user.id != settings.era_chair_user_id:
        raise SkipHandler
    now = datetime.now(YEREVAN)
    try:
        rows = await rows_of(bot, message.document, now)
        text, stamp = await preview(session, await roster(session, settings, now.date()), PLAN, rows)
    except PlanError as exc:
        await message.reply(f"План не загружен:\n{exc}"[:4000], parse_mode=None)
        return
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Загрузить и отправить", callback_data=f"plan27:go:{stamp}")],
        [InlineKeyboardButton(text="Не сейчас", callback_data="plan27:no")]]) if stamp else None
    # The button finds the file through this reply, so nothing has to be stored in between.
    await message.reply(text[:4000], reply_markup=markup, parse_mode=None)


@router.callback_query(F.data.regexp(r"^plan27:(no|go:[0-9a-f]{12})$"))
async def decide(call: CallbackQuery, user: User | None, session: AsyncSession, settings: Settings, bot: Bot) -> None:
    if not user or user.id != settings.era_chair_user_id:
        await call.answer("План загружает председатель.", show_alert=True)
        return
    source = getattr(call.message, "reply_to_message", None)
    if call.data == "plan27:no":
        await call.answer("Хорошо, ничего не загружено")
    elif source is None or source.document is None:
        await call.answer("Файл не найден. Пришлите его ещё раз.", show_alert=True)
        return
    else:
        await call.answer()
        now = datetime.now(YEREVAN)
        try:
            added, assigned = await load_plan(session, user, await roster(session, settings, now.date()), now, PLAN,
                                              await rows_of(bot, source.document, now), call.data.split(":")[2])
            await session.commit()
            result = f"✓ Загружено задач: {len(added)}. Уже у людей: {assigned}, остальные ждут назначений."
        except PlanError as exc:
            await session.rollback()
            result = f"План не загружен:\n{exc}"[:4000]
        await call.message.answer(result, parse_mode=None)
    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except TelegramAPIError:
        pass
