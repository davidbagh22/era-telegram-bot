"""/recruit — the same ten-question application as the Mini App, private chat only.

Every answer is saved as a draft at once. Submission needs two separate
confirmations: terms and data processing for selection.
"""
from datetime import datetime, timezone
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import User
from app.database.recruitment_2027 import RecruitmentApplication
from app.services import recruitment_2027 as r
from app.services.feature_flags import Feature, feature_enabled
from app.utils.constants import ApplicationStatus

router = Router(name="era_recruitment_2027")


class Form(StatesGroup):
    answering = State()


def button(text: str, data: str) -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(text=text, callback_data=data)]


def allowed(user: User | None, settings: Settings) -> bool:
    return bool(user and user.application_status == ApplicationStatus.APPROVED
                and feature_enabled(settings, Feature.GOALS_2027, user.telegram_id))


async def draft(session: AsyncSession, user: User, campaign_id: int, position: str) -> RecruitmentApplication | None:
    return await session.scalar(select(RecruitmentApplication).where(
        RecruitmentApplication.campaign_id == campaign_id, RecruitmentApplication.user_id == user.id,
        RecruitmentApplication.position == position))


@router.message(Command("recruit"), F.chat.type == "private")
async def start(message: Message, user: User | None, settings: Settings, session: AsyncSession, state: FSMContext):
    if not allowed(user, settings):
        await message.answer("Набор 2027 пока недоступен.")
        return
    await state.clear()
    now = datetime.now(timezone.utc)
    campaign = await r.current(session)
    if r.status(campaign, now) != "open":
        await message.answer("Сейчас приём заявок закрыт. Карточки должностей можно посмотреть в Mini App.")
        return
    vacant = {v["key"] for v in await r.vacancies(session, settings) if v["vacant"]}
    rows = [button(r.title(p), f"r27:card:{campaign.id}:{p}") for p in campaign.positions if p in vacant]
    if not rows:
        await message.answer("Свободных должностей в этом наборе не осталось.")
        return
    await message.answer("Выберите должность, чтобы открыть карточку:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("r27:card:"))
async def card(call: CallbackQuery, user: User | None, settings: Settings):
    if not allowed(user, settings):
        await call.answer()
        return
    _, _, cid, position = call.data.split(":")
    if position not in r.ROLE_INFO:
        await call.answer()
        return
    hours, practice = r.ROLE_INFO[position]
    goals = r.LEGAL_GOALS if position == "legal" else r.POSITIONS[position][1]
    text = (f"<b>{escape(r.title(position))}</b>\n\nНагрузка: {hours} ч в неделю.\n\nЗадачи:\n"
            + "\n".join("• " + escape(g) for g in goals)
            + f"\n\nОграничения: {escape(r.LIMITS)}\n\nУсловия: {escape(r.TERMS)}\n\n"
            f"Практическое задание (48 часов, до страницы): {escape(practice)}")
    await call.message.answer(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        button("Заполнить анкету", f"r27:go:{cid}:{position}")]))
    await call.answer()


async def ask(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    index = data["index"]
    hint = " (можно ответить «-»)" if index in r.OPTIONAL else ""
    await message.answer(f"Вопрос {index + 1} из {len(r.QUESTIONS)}{hint}\n\n{r.QUESTIONS[index]}")


@router.callback_query(F.data.startswith("r27:go:"))
async def begin(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession,
                state: FSMContext):
    if not allowed(user, settings):
        await call.answer()
        return
    _, _, cid, position = call.data.split(":")
    existing = await draft(session, user, int(cid), position)
    if existing and existing.status != "draft":
        await call.answer("Заявка на эту должность уже отправлена.", show_alert=True)
        return
    answers = list(existing.answers) if existing else [""] * len(r.QUESTIONS)
    index = next((i for i, a in enumerate(answers) if not a), len(r.QUESTIONS) - 1)
    await state.set_state(Form.answering)
    await state.update_data(cid=int(cid), position=position, answers=answers, index=index)
    if existing:
        await call.message.answer("Черновик сохранён — продолжаем с первого незаполненного вопроса.")
    await ask(call.message, state)
    await call.answer()


@router.message(StateFilter(Form.answering), F.chat.type == "private", F.text)
async def answer(message: Message, user: User | None, settings: Settings, session: AsyncSession,
                 state: FSMContext):
    data = await state.get_data()
    text = message.text.strip()
    if text.startswith("/"):
        await state.clear()
        await message.answer("Анкета приостановлена. Черновик сохранён, продолжить — /recruit.")
        return
    answers, index = data["answers"], data["index"]
    answers[index] = "" if (index in r.OPTIONAL and text == "-") else text[:r.ANSWER_LIMIT]
    try:
        await r.save(session, settings, user, data["cid"], data["position"], answers, submit=False, terms=False,
                     consent=False, reserve_consent=False, now=datetime.now(timezone.utc))
        await session.commit()
    except r.RecruitmentError as exc:
        await state.clear()
        await message.answer(str(exc))
        return
    if index + 1 < len(r.QUESTIONS):
        await state.update_data(answers=answers, index=index + 1)
        await ask(message, state)
        return
    await state.update_data(answers=answers, reserve=False)
    summary = "\n\n".join(f"<b>{i + 1}.</b> {escape(a or '—')}" for i, a in enumerate(answers))
    await message.answer("Проверьте ответы:\n\n" + summary[:3500], parse_mode="HTML")
    await confirm_card(message, False)


async def confirm_card(message: Message, reserve: bool) -> None:
    mark = "☑" if reserve else "☐"
    await message.answer(
        "Перед отправкой подтвердите, что ознакомились с обязанностями, нагрузкой, оценкой, отчётностью, "
        "правилами чатов, конфиденциальностью и ограничениями, и даёте согласие на обработку данных "
        "только для отбора. Участие добровольное.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            button(f"{mark} Согласен на кадровый резерв", "r27:reserve"),
            button("Подтверждаю условия и согласие — отправить", "r27:send"),
            button("Оставить черновиком", "r27:later"),
        ]))


@router.callback_query(StateFilter(Form.answering), F.data == "r27:reserve")
async def reserve(call: CallbackQuery, state: FSMContext):
    value = not (await state.get_data()).get("reserve", False)
    await state.update_data(reserve=value)
    await call.message.edit_reply_markup(reply_markup=None)
    await confirm_card(call.message, value)
    await call.answer()


@router.callback_query(StateFilter(Form.answering), F.data == "r27:later")
async def later(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_reply_markup(reply_markup=None)
    await call.message.answer("Черновик сохранён. Вернуться — /recruit или Mini App.")
    await call.answer()


@router.callback_query(StateFilter(Form.answering), F.data == "r27:send")
async def send(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession,
               state: FSMContext):
    data = await state.get_data()
    try:
        await r.save(session, settings, user, data["cid"], data["position"], data["answers"], submit=True,
                     terms=True, consent=True, reserve_consent=bool(data.get("reserve")),
                     now=datetime.now(timezone.utc))
        await session.commit()
    except r.RecruitmentError as exc:
        await call.answer(str(exc), show_alert=True)
        return
    await state.clear()
    await call.message.edit_reply_markup(reply_markup=None)
    await call.message.answer("Заявка принята. Статус и практическое задание — в Mini App, раздел «Набор 2027».")
    await call.answer()
