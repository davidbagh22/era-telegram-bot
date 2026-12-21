"""Recruitment 2027 in the private chat: positions, cards, the ten-question form and submission.

Buttons carry the campaign and position, so a flow can be continued from any message
or device. Every answer is saved on the server at once; nothing is cut silently.
``/recruit`` and the ``r27_apply`` / ``r27_roles`` start links open the same menu.
"""
from datetime import datetime, timezone
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import User
from app.database.recruitment_2027 import RecruitmentApplication
from app.services import recruitment_2027 as r
from app.services.feature_flags import Feature, feature_enabled
from app.utils.constants import ApplicationStatus

router = Router(name="era_recruitment_2027")
PAGE = 3500
STATUS = {
    "draft": "Черновик", "submitted": "Заявка принята", "interview": "Собеседование и практика",
    "recommended": "На решении председателя", "reserve": "Кадровый резерв",
    "rejected": "Отбор завершён без назначения", "approved": "Кандидатура одобрена",
    "appointed": "Назначение оформлено", "withdrawn": "Заявка отозвана",
}


class Form(StatesGroup):
    answering = State()
    naming = State()


def kb(*rows: tuple[str, str]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d)] for t, d in rows])


def allowed(user: User | None, settings: Settings) -> bool:
    return bool(user and user.application_status == ApplicationStatus.APPROVED
                and feature_enabled(settings, Feature.GOALS_2027, user.telegram_id))


def now() -> datetime:
    return datetime.now(timezone.utc)


async def open_positions(session: AsyncSession, settings: Settings) -> tuple[object, list[str]]:
    campaign = await r.current(session)
    if r.status(campaign, now()) != "open":
        return campaign, []
    vacant = {v["key"] for v in await r.vacancies(session, settings) if v["vacant"]}
    return campaign, [p for p in campaign.positions if p in vacant]


async def application(session: AsyncSession, user: User, cid: int, position: str) -> RecruitmentApplication | None:
    return await session.scalar(select(RecruitmentApplication).where(
        RecruitmentApplication.campaign_id == cid, RecruitmentApplication.user_id == user.id,
        RecruitmentApplication.position == position).execution_options(populate_existing=True))


# ----- menu and cards ------------------------------------------------------------------------

async def show_menu(target: Message, session: AsyncSession, settings: Settings, mode: str) -> None:
    """``mode`` a — choose a position to apply, r — read the cards."""
    campaign, positions = await open_positions(session, settings)
    if not positions:
        await target.answer("Сейчас приём заявок закрыт.")
        return
    rows = []
    for item in r.menu(positions):
        keys = item["positions"]
        if keys[0] not in dict(r.DEPARTMENTS) and keys[0] not in r.DEPUTY_OF:
            action = "form" if mode == "a" else "card"
            rows.append((item["label"], f"r27:{action}:{campaign.id}:{keys[0]}"))
        else:
            rows.append((item["label"], f"r27:dept:{campaign.id}:{mode}:{keys[0].removesuffix('_dep')}"))
    head = "<b>Выбери должность</b>" if mode == "a" else "<b>Должности в руководящей команде «ЭРЫ»</b>"
    await target.answer(head, parse_mode="HTML", reply_markup=kb(*rows))


@router.message(Command("recruit"), F.chat.type == "private")
async def recruit(message: Message, user: User | None, settings: Settings, session: AsyncSession, state: FSMContext):
    if not allowed(user, settings):
        await message.answer("Набор 2027 пока недоступен.")
        return
    await state.clear()
    await show_menu(message, session, settings, "a")


@router.message(CommandStart(deep_link=True, magic=F.args.in_({"r27_apply", "r27_roles"})), F.chat.type == "private")
async def from_group(message: Message, user: User | None, settings: Settings, session: AsyncSession,
                     state: FSMContext):
    if not allowed(user, settings):
        await message.answer("Набор 2027 доступен участникам «ЭРЫ».")
        return
    await state.clear()
    mode = "a" if message.text.split(maxsplit=1)[1].strip() == "r27_apply" else "r"
    await show_menu(message, session, settings, mode)


@router.callback_query(F.data.regexp(r"^r27:(apply|roles):\d+$"))
async def menu(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession):
    if allowed(user, settings):
        await show_menu(call.message, session, settings, "a" if call.data.split(":")[1] == "apply" else "r")
    await call.answer()


@router.callback_query(F.data.startswith("r27:dept:"))
async def department(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession):
    if not allowed(user, settings):
        await call.answer()
        return
    _, _, cid, mode, key = call.data.split(":")
    _, positions = await open_positions(session, settings)
    action = "form" if mode == "a" else "card"
    rows = [(label, f"r27:{action}:{cid}:{p}") for p, label in ((key, "Руководитель"), (f"{key}_dep", "Заместитель"))
            if p in positions]
    rows.append(("Назад", f"r27:{'apply' if mode == 'a' else 'roles'}:{cid}"))
    await call.message.answer(f"<b>{escape(r.SECTION.get(key, ''))}</b>", parse_mode="HTML", reply_markup=kb(*rows))
    await call.answer()


def card_text(position: str) -> str:
    c = r.card(position)
    parts = [f"<b>{escape(c['title'])}</b>", escape(c["meta"])]
    parts += [escape(c[k]) for k in ("quote", "intro", "note") if c.get(k)]
    if c["goals"]:
        parts.append(f"<b>{escape(c['goals_title'])}</b>\n" + "\n".join("• " + escape(g) for g in c["goals"]))
    if c.get("work"):
        parts.append("<b>Как будет устроена работа</b>\n" + escape(c["work"]))
    return "\n\n".join(parts)


def terms_text(position: str) -> str:
    c = r.card(position)
    return ("<b>Условия работы</b>\n\n" + escape(c["conditions"]) + "\n\n<b>Что нужно согласовать с председателем</b>"
            f"\n\n{escape(c['approvals'])}\n\n{escape(c['no_guarantee'])}\n\n<b>Практическое задание</b>\n\n"
            f"{escape(c['practice'])}\n\nНа ответ — <b>48 часов с момента выдачи задания</b>. Объём — до одной "
            "страницы. Сейчас можно просто ознакомиться с заданием.")


@router.callback_query(F.data.regexp(r"^r27:(card|pos):\d+:\w+$"))
async def show_card(call: CallbackQuery, user: User | None, settings: Settings):
    _, _, cid, position = call.data.split(":")
    if not allowed(user, settings) or position not in r.ROLE_INFO:
        await call.answer()
        return
    await call.message.answer(card_text(position), parse_mode="HTML", reply_markup=kb(
        ("Подать заявку", f"r27:form:{cid}:{position}"), ("Условия и задание", f"r27:terms:{cid}:{position}"),
        ("Все должности", f"r27:roles:{cid}")))
    await call.answer()


@router.callback_query(F.data.startswith("r27:terms:"))
async def show_terms(call: CallbackQuery, user: User | None, settings: Settings):
    _, _, cid, position = call.data.split(":")
    if not allowed(user, settings) or position not in r.ROLE_INFO:
        await call.answer()
        return
    await call.message.answer(terms_text(position), parse_mode="HTML", reply_markup=kb(
        ("Подать заявку", f"r27:form:{cid}:{position}"), ("К описанию", f"r27:card:{cid}:{position}")))
    await call.answer()


# ----- the form ------------------------------------------------------------------------------

async def ask(message: Message, state: FSMContext, cid: int, position: str, index: int, editing: bool) -> None:
    await state.set_state(Form.answering)
    await state.update_data(cid=cid, position=position, index=index, editing=editing)
    rows = []
    if index in r.OPTIONAL:
        rows.append(("Пропустить", f"r27:skip:{cid}:{position}"))
    rows.append(("Оставить черновик", f"r27:later:{cid}:{position}"))
    await message.answer(f"<b>Вопрос {index + 1} из {len(r.QUESTIONS)}</b>\n\n{escape(r.QUESTIONS[index])}\n\n"
                         f"<i>До {r.ANSWER_LIMIT} символов.</i>", parse_mode="HTML", reply_markup=kb(*rows))


async def proceed(message: Message, session: AsyncSession, state: FSMContext, user: User, cid: int,
                  position: str, after: int | None = None, to_review: bool = False) -> None:
    """Next empty question after ``after`` (or the first required gap), otherwise the full review."""
    data = await state.get_data()
    app = await application(session, user, cid, position)
    answers = r.check_answers(app.answers if app else [])
    if app is None:
        await ask(message, state, cid, position, 0, False)
        return
    if not (to_review or data.get("editing")):
        ahead = [i for i in range(len(r.QUESTIONS)) if not answers[i]
                 and (i > after if after is not None else i not in r.OPTIONAL)]
        required = [i for i, a in enumerate(answers) if not a and i not in r.OPTIONAL]
        nxt = ahead[0] if ahead else (required[0] if required else None)
        if nxt is not None:
            await ask(message, state, cid, position, nxt, False)
            return
    await state.clear()
    await review(message, user, app, cid, position)


@router.callback_query(F.data.startswith("r27:form:"))
async def begin(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession,
                state: FSMContext):
    if not allowed(user, settings):
        await call.answer()
        return
    _, _, cid, position = call.data.split(":")
    campaign, positions = await open_positions(session, settings)
    if campaign is None or campaign.id != int(cid) or position not in positions:
        await call.answer("Приём заявок на эту должность закрыт.", show_alert=True)
        return
    app = await application(session, user, int(cid), position)
    if app and app.status != "draft":
        await call.answer("Заявка на эту должность уже отправлена.", show_alert=True)
        return
    await call.answer()
    await call.message.answer(f"Анкета на должность\n<b>{escape(r.title(position))}</b>\n\n"
                              "10 вопросов. Ответы сохраняются после каждого сообщения, вернуться можно в любой "
                              "момент.", parse_mode="HTML")
    if not r.display_name(user, app.applicant_name if app else None):
        await state.set_state(Form.naming)
        await state.update_data(cid=int(cid), position=position)
        await call.message.answer("Как тебя зовут? Напиши имя и фамилию для анкеты.")
        return
    await state.clear()
    await proceed(call.message, session, state, user, int(cid), position)


async def reset(session: AsyncSession, user: User) -> None:
    """Drop the failed change; reload the user so later reads do not hit an expired object."""
    await session.rollback()
    await session.refresh(user)


async def store(message: Message, session: AsyncSession, settings: Settings, user: User, cid: int, position: str,
                **kw) -> bool:
    try:
        await r.save(session, settings, user, cid, position, submit=False, terms=False, consent=False,
                     reserve_consent=kw.pop("reserve", False), now=now(), **kw)
        await session.commit()
        return True
    except (r.RecruitmentError, IntegrityError) as exc:
        await reset(session, user)
        await message.answer(str(exc) if isinstance(exc, r.RecruitmentError) else "Анкета изменилась. Открой её снова.")
        return False


@router.message(StateFilter(Form.naming), F.chat.type == "private", F.text)
async def naming(message: Message, user: User | None, settings: Settings, session: AsyncSession, state: FSMContext):
    data = await state.get_data()
    name = " ".join(message.text.split())
    if message.text.startswith("/") or not name:
        await state.clear()
        await message.answer("Анкета приостановлена. Черновик сохранён.")
        return
    if len(name) > 160:
        await message.answer("Слишком длинно. Напиши только имя и фамилию.")
        return
    app = await application(session, user, data["cid"], data["position"])
    if not await store(message, session, settings, user, data["cid"], data["position"], answers=None, name=name,
                       reserve=bool(app and app.reserve_consent)):
        await state.clear()
        return
    await state.clear()
    await proceed(message, session, state, user, data["cid"], data["position"], to_review=bool(data.get("back")))


@router.message(StateFilter(Form.answering), F.chat.type == "private", F.text)
async def answer(message: Message, user: User | None, settings: Settings, session: AsyncSession, state: FSMContext):
    data = await state.get_data()
    text = message.text.strip()
    if text.startswith("/"):
        await state.clear()
        await message.answer("Анкета приостановлена. Черновик сохранён, вернуться можно через «Подать заявку».")
        return
    if len(text) > r.ANSWER_LIMIT:
        await message.answer(f"Ответ длиннее {r.ANSWER_LIMIT} символов: сейчас {len(text)}. Сократи его и отправь "
                             "снова. Твой текст ниже, его можно скопировать.")
        await message.answer(text[:4000])
        return
    app = await application(session, user, data["cid"], data["position"])
    if not await store(message, session, settings, user, data["cid"], data["position"], answers=[text],
                       index=data["index"], reserve=bool(app and app.reserve_consent)):
        await state.clear()
        return
    await proceed(message, session, state, user, data["cid"], data["position"], after=data["index"])


@router.callback_query(F.data.startswith("r27:skip:"))
async def skip(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession, state: FSMContext):
    _, _, cid, position = call.data.split(":")
    data = await state.get_data()
    if not allowed(user, settings) or data.get("index") not in r.OPTIONAL:
        await call.answer()
        return
    app = await application(session, user, int(cid), position)
    if await store(call.message, session, settings, user, int(cid), position, answers=[""], index=data["index"],
                   reserve=bool(app and app.reserve_consent)):
        await proceed(call.message, session, state, user, int(cid), position, after=data["index"])
    await call.answer()


@router.callback_query(F.data.startswith("r27:later:"))
async def later(call: CallbackQuery, state: FSMContext):
    _, _, cid, position = call.data.split(":")
    await state.clear()
    await call.message.answer("Черновик сохранён. Вернуться можно в любой момент.", reply_markup=kb(
        ("Продолжить анкету", f"r27:form:{cid}:{position}")))
    await call.answer()


def pages(answers: list[str]) -> list[str]:
    blocks = [f"<b>{i + 1}. {escape(q)}</b>\n{escape(answers[i]) if answers[i] else '<i>Без ответа</i>'}"
              for i, q in enumerate(r.QUESTIONS)]
    out, current = [], ""
    for block in blocks:
        if current and len(current) + len(block) + 2 > PAGE:
            out.append(current)
            current = ""
        current = f"{current}\n\n{block}" if current else block
    return out + [current]


async def review(message: Message, user: User, app: RecruitmentApplication, cid: int, position: str) -> None:
    name = r.display_name(user, app.applicant_name)
    handle = f"@{escape(user.username)}" if user.username else "Ник не указан"
    await message.answer(f"<b>Проверь анкету</b>\n\n{escape(name)} · {handle}\n{escape(r.title(position))}",
                         parse_mode="HTML")
    for text in pages(r.check_answers(app.answers)):
        await message.answer(text, parse_mode="HTML")
    await message.answer("Всё верно?", reply_markup=kb(
        ("Изменить ответ", f"r27:edit:{cid}:{position}"), ("Уточнить имя", f"r27:name:{cid}:{position}"),
        ("Оставить черновик", f"r27:later:{cid}:{position}"), ("Отправить заявку", f"r27:conf:{cid}:{position}")))


@router.callback_query(F.data.startswith("r27:edit:"))
async def edit(call: CallbackQuery, user: User | None, settings: Settings):
    _, _, cid, position = call.data.split(":")
    if allowed(user, settings):
        numbers = [InlineKeyboardButton(text=str(i + 1), callback_data=f"r27:q:{cid}:{position}:{i}")
                   for i in range(len(r.QUESTIONS))]
        await call.message.answer("Какой ответ изменить?", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            numbers[:5], numbers[5:], [InlineKeyboardButton(text="Назад", callback_data=f"r27:rev:{cid}:{position}")]]))
    await call.answer()


@router.callback_query(F.data.startswith("r27:q:"))
async def edit_one(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession,
                   state: FSMContext):
    _, _, cid, position, index = call.data.split(":")
    app = await application(session, user, int(cid), position) if allowed(user, settings) else None
    if app is None or app.status != "draft":
        await call.answer("Анкета уже отправлена или не найдена.", show_alert=True)
        return
    await ask(call.message, state, int(cid), position, int(index), True)
    await call.answer()


@router.callback_query(F.data.startswith("r27:name:"))
async def rename(call: CallbackQuery, user: User | None, settings: Settings, state: FSMContext):
    _, _, cid, position = call.data.split(":")
    if allowed(user, settings):
        await state.set_state(Form.naming)
        await state.update_data(cid=int(cid), position=position, back=True)
        await call.message.answer("Напиши имя и фамилию так, как они должны быть в анкете.")
    await call.answer()


@router.callback_query(F.data.startswith("r27:rev:"))
async def back_to_review(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession):
    _, _, cid, position = call.data.split(":")
    app = await application(session, user, int(cid), position) if allowed(user, settings) else None
    if app and app.status == "draft":
        await review(call.message, user, app, int(cid), position)
    await call.answer()


def confirm_markup(cid: str, position: str, flags: str) -> InlineKeyboardMarkup:
    terms, consent, reserve = (f == "1" for f in flags)
    box = lambda on: "☑" if on else "☐"  # noqa: E731
    base = f"r27:tg:{cid}:{position}"
    toggle = lambda i: base + ":" + flags[:i] + ("0" if flags[i] == "1" else "1") + flags[i + 1:]  # noqa: E731
    rows = [(f"{box(terms)} Принимаю условия работы", toggle(0)),
            (f"{box(consent)} Согласен на обработку данных для отбора", toggle(1)),
            (f"{box(reserve)} Готов войти в кадровый резерв (по желанию)", toggle(2))]
    if terms and consent:
        rows.append(("Отправить заявку", f"r27:send:{cid}:{position}:{flags}"))
    rows.append(("Назад к анкете", f"r27:rev:{cid}:{position}"))
    return kb(*rows)


@router.callback_query(F.data.regexp(r"^r27:conf:\d+:\w+$"))
async def confirm(call: CallbackQuery, user: User | None, settings: Settings):
    """Full conditions before submission, even if «Подать заявку» was pressed straight away."""
    _, _, cid, position = call.data.split(":")
    if allowed(user, settings) and position in r.ROLE_INFO:
        await call.message.answer(
            terms_text(position) + "\n\n<b>Кто получит анкету</b>\n\nАнкету получит председатель «ЭРЫ» Давид "
            "Багдасарян. Данные используются только для отбора. Участие в кадровом резерве добровольное.",
            parse_mode="HTML", reply_markup=confirm_markup(cid, position, "000"))
    await call.answer()


@router.callback_query(F.data.regexp(r"^r27:tg:\d+:\w+:[01]{3}$"))
async def toggle(call: CallbackQuery, user: User | None, settings: Settings):
    _, _, cid, position, flags = call.data.split(":")
    if allowed(user, settings):
        await call.message.edit_reply_markup(reply_markup=confirm_markup(cid, position, flags))
    await call.answer()


@router.callback_query(F.data.regexp(r"^r27:send:\d+:\w+:[01]{3}$"))
async def send(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession, state: FSMContext):
    _, _, cid, position, flags = call.data.split(":")
    if not allowed(user, settings):
        await call.answer()
        return
    terms, consent, reserve = (f == "1" for f in flags)
    try:
        app = await r.save(session, settings, user, int(cid), position, None, submit=True, terms=terms,
                           consent=consent, reserve_consent=reserve, now=now())
        await session.commit()
    except r.RecruitmentError as exc:
        await reset(session, user)
        await call.answer(str(exc), show_alert=True)
        return
    except IntegrityError:
        await reset(session, user)
        await call.answer("Заявка уже отправлена.", show_alert=True)
        return
    except Exception:  # noqa: BLE001 - keep answers and show a retry instead of a false confirmation
        await reset(session, user)
        await call.answer("Не получилось сохранить заявку. Ответы на месте, попробуй ещё раз.", show_alert=True)
        return
    await state.clear()
    await call.message.edit_reply_markup(reply_markup=None)
    await call.message.answer(f"<b>Заявка №{app.id:03d} принята</b>\n\n{escape(r.title(position))}\n\n"
                              "Все ответы сохранены. Следить за отбором можно в разделе «Мои заявки».",
                              parse_mode="HTML", reply_markup=kb(("Мои заявки", "r27:mine")))
    await call.answer()


@router.callback_query(F.data == "r27:mine")
async def mine(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession):
    if not allowed(user, settings):
        await call.answer()
        return
    rows = list(await session.scalars(select(RecruitmentApplication).where(
        RecruitmentApplication.user_id == user.id).order_by(RecruitmentApplication.id)))
    lines = []
    for app in rows:
        line = f"<b>{escape(r.title(app.position))}</b>\n{STATUS.get(app.status, app.status)}"
        if app.status != "draft":
            line = f"№{app.id:03d} · " + line
        if app.status == "interview" and app.practice_due:
            from app.services.recruitment_pdf import when
            line += f"\nПрактическое задание до {when(app.practice_due)} по Еревану"
        lines.append(line)
    await call.message.answer("\n\n".join(lines) or "Заявок пока нет.", parse_mode="HTML")
    await call.answer()
