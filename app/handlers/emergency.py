from aiogram import F, Bot, Router
from aiogram.filters import Command, CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import Event, EventActivity, EventRegistration, Task, User
from app.handlers.faq_start import try_handle_faq_payload
from app.handlers.participant.event_activities_block15 import (
    ACTIVE_REGISTRATION_STATUSES,
    ALLOWED_PROOF_TYPES,
    ActivityProofStates,
)
from app.handlers.participant.event_activities_block15 import (
    _notify_proof as notify_activity_proof,
)
from app.handlers.participant.navigation import (
    _approved,
    _has_admin_access,
    _send_event_list,
    _send_main_menu,
    _send_personal_cabinet,
    send_help_hub,
)
from app.keyboards.bot_shell import HELP_BUTTON_ALIASES, contact_keyboard
from app.keyboards.common import registration_keyboard, subscription_keyboard
from app.keyboards.participant import open_app_button, project_menu_keyboard
from app.services import event_activity_service, event_qr_service, task_service
from app.services.points_service import total_points
from app.services.subscription_service import SubscriptionCheckError, is_channel_member
from app.states.growth import TaskSubmissionStates
from app.utils import texts
from app.utils.constants import PRIVILEGED_ROLES
from app.utils.deep_links import (
    ATTENDANCE_PREFIX,
    miniapp_events_url,
    parse_activity_submit_payload,
    parse_attendance_payload,
    parse_task_submit_payload,
)

router = Router(name="emergency")
# Mounted ahead of all stateful form routers so persistent reply buttons
# never get swallowed as free-text input during active FSM flows.
persistent_navigation_router = Router(name="emergency_navigation")

MENU_BUTTONS = {
    "🔥 Открыть ЭРА",
    "👤 Личный кабинет",
    "📅 Афиша",
    "💡 Проекты",
    "⭐ Возможности",
    "💬 Связь",
    "❓ Вопросы и связь",
    "⚙️ Панель",
    "🧭 Главное меню",
}
CANCEL_TEXTS = {"Отмена", "отмена", "❌ Отмена", "Отменить", "отменить"}


async def _subscription_ok(
    bot: Bot, telegram_id: int, settings: Settings
) -> bool | None:
    try:
        return await is_channel_member(bot, telegram_id, settings)
    except SubscriptionCheckError:
        return None


async def _send_miniapp_entry(message: Message, user: User, settings: Settings) -> None:
    url = getattr(settings, "effective_miniapp_url", "")
    if not url:
        await _send_main_menu(message, user, settings)
        return
    await message.answer(
        "Нажмите кнопку ниже, чтобы войти в ЭРА через Telegram.",
        reply_markup=open_app_button(url, label="🔥 Открыть ЭРА"),
    )


async def _answer_unapproved(message: Message, user: User | None, settings: Settings | None) -> None:
    from app.handlers.registration import answer_unapproved_status

    await answer_unapproved_status(message, user, settings)


@router.message(CommandStart(), F.chat.type != "private")
async def group_start(message: Message, bot: Bot, state: FSMContext) -> None:
    await state.clear()
    me = await bot.get_me()
    await message.answer(
        "Регистрация проходит в личном чате с ботом. Откройте бот и нажмите Start.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[
                InlineKeyboardButton(
                    text="Открыть бот",
                    url=f"https://t.me/{me.username}?start=registration",
                )
            ]]
        ),
    )


async def _try_event_attendance_from_deep_link(
    message: Message,
    user: User,
    session: AsyncSession,
    settings: Settings,
    command: CommandObject | None,
) -> bool:
    if command is None or not command.args:
        return False
    if not command.args.startswith(f"{ATTENDANCE_PREFIX}_"):
        return False
    event_id = parse_attendance_payload(command.args, settings.bot_token)
    if event_id is None:
        return False
    if not _approved(user):
        await message.answer("Отметка посещения доступна после одобрения заявки в ЭРА.")
        return True
    try:
        result = await event_qr_service.check_in(
            session,
            event_id=event_id,
            user_id=user.id,
            settings=settings,
        )
    except ValueError as exc:
        code = str(exc)
        messages = {
            "event_not_found": "Это мероприятие больше недоступно.",
            "event_not_open": "QR вход для этого мероприятия сейчас закрыт.",
            "not_registered": "Вы не зарегистрированы на это мероприятие. Сначала займите место в разделе «События».",
            "registration_not_active": "Ваша регистрация на это мероприятие не активна.",
            "too_early": "QR вход ещё не открыт. Он станет доступен ближе к началу мероприятия.",
            "too_late": "Время QR входа уже завершилось.",
        }
        await message.answer(
            messages.get(
                code,
                "Не удалось подтвердить посещение. Обратитесь к организатору.",
            )
        )
        return True

    if result.already_attended:
        if result.requires_selfie:
            await message.answer(
                f"✅ Вход на «{result.event.title}» уже отмечен.\n\n"
                "Для подтверждения участия и начисления баллов осталось отправить фото с мероприятия.",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[[
                        InlineKeyboardButton(
                            text="📸 Подтвердить участие",
                            callback_data=f"selfie:start:{result.event.id}",
                        )
                    ]]
                ),
            )
        else:
            await message.answer(
                f"✅ Вы уже отмечены на мероприятии «{result.event.title}». Повторно ничего делать не нужно."
            )
        return True

    if result.requires_selfie:
        await message.answer(
            f"✅ Вы на месте\n\nВход на «{result.event.title}» отмечен.\n\n"
            "Для подтверждения участия и начисления баллов отправьте фото с мероприятия.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[
                    InlineKeyboardButton(
                        text="📸 Подтвердить участие",
                        callback_data=f"selfie:start:{result.event.id}",
                    )
                ]]
            ),
        )
        return True

    points_line = (
        f"\n\n+{result.points_awarded} баллов уже добавлено в ваш путь."
        if result.points_awarded
        else ""
    )
    await message.answer(
        f"✅ Вы на месте\n\nПосещение «{result.event.title}» подтверждено.{points_line}"
    )
    return True


async def _try_start_task_submission_from_deep_link(
    message: Message,
    user: User,
    state: FSMContext,
    session: AsyncSession,
    command: CommandObject | None,
) -> bool:
    """Mini App "Отправить результат" hands off here — uploads stay bot-only."""
    if command is None or not command.args:
        return False
    task_id = parse_task_submit_payload(command.args)
    if task_id is None:
        return False
    task = await session.get(Task, task_id)
    if (
        task is None
        or task.status in task_service.ARCHIVE_STATUSES
        or not await task_service.can_submit(session, task, user)
    ):
        # Recognized deep link must not fall through to a silent home screen.
        await message.answer(
            "Эта задача больше недоступна для отправки результата. "
            "Откройте актуальный список задач в приложении ЭРА."
        )
        return True
    await state.set_state(TaskSubmissionStates.result)
    await state.update_data(task_id=task.id)
    await message.answer(
        f"Отправьте результат по задаче «{task.title}» текстом, фотографией, видео или файлом"
    )
    return True


async def _try_start_activity_submission_from_deep_link(
    message: Message,
    user: User,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
    settings: Settings,
    command: CommandObject | None,
) -> bool:
    """Mini App Event Activities hands off here; uploads stay a Bot FSM."""
    if command is None or not command.args:
        return False
    activity_id = parse_activity_submit_payload(command.args)
    if activity_id is None:
        return False
    activity = await session.get(EventActivity, activity_id)
    if activity is None or not activity.is_active:
        await message.answer(
            "Эта активность больше недоступна. Откройте карточку мероприятия в приложении ЭРА."
        )
        return True
    registration = await session.scalar(
        select(EventRegistration).where(
            EventRegistration.event_id == activity.event_id,
            EventRegistration.user_id == user.id,
            EventRegistration.status.in_(ACTIVE_REGISTRATION_STATUSES),
        )
    )
    if registration is None:
        await message.answer(
            "Отправка доступна только участникам с активной регистрацией на это мероприятие."
        )
        return True
    existing = await event_activity_service.get_submission(session, activity.id, user.id)
    if existing and existing.status == "approved":
        await message.answer("Эта активность уже принята. Повторная отправка закрыта.")
        return True
    if existing and existing.status == "pending":
        await message.answer("Ваш результат уже на проверке.")
        return True
    proof_type = activity.submission_type if activity.submission_type in ALLOWED_PROOF_TYPES else "text"
    if proof_type == "manual":
        submission = await event_activity_service.submit_manual(session, activity, user)
        event = await session.get(Event, activity.event_id)
        # Commit before Telegram I/O so a notice never outruns a durable row (#529).
        await session.commit()
        await notify_activity_proof(bot, settings, submission, activity, event, user)
        await message.answer("Заявка отправлена на проверку.")
        return True
    await state.set_state(ActivityProofStates.proof)
    await state.update_data(activity_id=activity.id, proof_type=proof_type)
    prompts = {
        "photo": "Отправьте фотографию.",
        "link": "Отправьте ссылку.",
        "text": "Отправьте текстовое подтверждение.",
        "file": "Отправьте документ или файл.",
    }
    await message.answer(
        f"✨ {activity.title}\n\n{activity.description}\n\n"
        f"Баллы: +{activity.points}\n{prompts[proof_type]}"
    )
    return True


@router.message(StateFilter("*"), CommandStart(), F.chat.type == "private")
@router.message(StateFilter("*"), Command("menu"), F.chat.type == "private")
async def rescue_start(
    message: Message,
    bot: Bot,
    user: User | None,
    settings: Settings,
    state: FSMContext,
    session: AsyncSession,
    command: CommandObject | None = None,
) -> None:
    if command and command.args == "media_join":
        from app.services.media_membership_service import request_join, send_welcome
        try:
            joined = await request_join(session, message.from_user.id, user)
        except ValueError as exc:
            await message.answer({
                "media_join_forbidden": "Вступление в медиаотдел недоступно для этого профиля.",
                "media_invitation_disabled": "Приглашение в медиаотдел сейчас отключено.",
            }.get(str(exc), "Медиаотдел временно недоступен. Попробуйте позже."))
            return
        await session.commit()
        if joined in {"joined", "already_joined"}:
            await send_welcome(bot, settings, user)
            if joined == "already_joined":
                await message.answer("Вы уже состоите в медиаотделе. Откройте раздел «Медиа» в приложении ЭРА.")
            return
    if command and command.args and command.args.startswith("spy_"):
        from app.handlers.era_spyfall import activate_private
        if await activate_private(message, command.args, session, user):
            return
    if command and command.args in {"admin_task_attention", "admin_question_attention"}:
        from app.services.admin_dashboard_service import has_dashboard_access
        if not has_dashboard_access(user, settings, message.from_user.id):
            await message.answer("Доступ отсутствует.")
            return
        is_task_queue = command.args == "admin_task_attention"
        await message.answer(
            "Рабочая очередь: задачи требуют внимания." if is_task_queue else "Рабочая очередь: обращения.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(
                    text="Открыть задачи" if is_task_queue else "Открыть обращения",
                    callback_data="admin:taskattention:page:0" if is_task_queue else "admin:questions",
                )
            ]]),
        )
        return
    from app.handlers.registration import offer_registration_resume
    if (user is None or user.application_status in {'rejected', 'needs_info'}) and await offer_registration_resume(message, state):
        return
    await state.clear()
    subscribed = await _subscription_ok(bot, message.from_user.id, settings)
    if subscribed is False:
        await message.answer(
            texts.SUBSCRIPTION_REQUIRED,
            reply_markup=subscription_keyboard(settings.era_channel_url),
        )
        return
    if subscribed is None and not _approved(user):
        await message.answer(
            getattr(
                texts,
                "SUBSCRIPTION_CHECK_UNAVAILABLE",
                "Проверка подписки временно недоступна. Попробуйте немного позже.",
            ),
            reply_markup=subscription_keyboard(settings.era_channel_url),
        )
        return
    if user is None:
        await message.answer(texts.WELCOME, reply_markup=registration_keyboard())
        return
    if user.application_status in {'rejected', 'needs_info'}:
        from app.handlers.registration import application_status_message
        from app.keyboards.registration import pending_registration_keyboard
        from app.handlers.registration import can_ask_as_rejected
        await message.answer(application_status_message(user.application_status), reply_markup=pending_registration_keyboard(
            settings.era_channel_url, can_reapply=not user.is_archived and not user.is_blocked,
            can_ask=can_ask_as_rejected(user)))
        return
    if command and command.args == "miniapp" and _approved(user):
        # Recover old simple-mode buttons and replace the persistent keyboard
        # before offering an inline WebApp launch with signed initData.
        await _send_main_menu(message, user, settings, session=session)
        await _send_miniapp_entry(message, user, settings)
        return
    if command and command.args and command.args.startswith('attend2_'):
        from app.services import event_attendance_service
        if not _approved(user) or not event_attendance_service.attendance_v2_enabled(settings, message.from_user.id):
            await message.answer('Подтверждение посещения пока недоступно для этого профиля.')
            return
        parsed = event_attendance_service.parse_confirmation_payload(command.args)
        if parsed is None:
            await message.answer('Ссылка подтверждения недействительна. Попросите актуальный код у организатора.')
            return
        event_id, code = parsed
        try:
            result = await event_attendance_service.confirm_attendance(session, event_id, user.id, code)
        except ValueError as exc:
            messages = {'not_registered': 'Сначала зарегистрируйтесь на это мероприятие.',
                        'registration_not_active': 'Ваша регистрация на мероприятие не активна.',
                        'attendance_not_open': 'Подтверждение посещения закрыто или мероприятие ещё не завершено.',
                        'invalid_attendance_code': 'Код недействителен. Попросите актуальный код у организатора.',
                        'event_not_found': 'Мероприятие не найдено.'}
            await message.answer(messages.get(str(exc), 'Не удалось подтвердить посещение. Обратитесь к организатору.'))
            return
        from app.services.referral_service import award_first_event_referral
        await award_first_event_referral(session, invitee_user_id=user.id, event_id=event_id)
        await session.commit()
        await message.answer('Посещение уже подтверждено. Повторного начисления нет.' if result.already_confirmed
                             else f'✅ Посещение подтверждено. Начислено баллов: {result.points_awarded}.')
        return
    if command and command.args and (command.args == "games" or command.args.startswith("game_")):
        from app.handlers.era_game_room import show_game_cabinet
        mode = command.args[5:] if command.args.startswith("game_") else None
        await show_game_cabinet(message, settings, session, user, mode=mode)
        return
    if command and command.args == 'bookclub':
        from app.handlers.book_club import show_home
        await show_home(message, user, settings, session)
        return
    if command and command.args == 'tasks_catalog' and _approved(user):
        from app.services.public_task_catalog_service import show_catalog
        await show_catalog(message, session, user)
        return
    # Group-chat /links deep links (chat.py): must not fall through to a bare
    # home screen — that looks like a broken button to the participant.
    if command and command.args == "events":
        if not _approved(user):
            await _answer_unapproved(message, user, settings)
            return
        await message.answer(
            texts.EVENTS_MOVED,
            reply_markup=open_app_button(
                miniapp_events_url(settings.effective_miniapp_url),
                label="📅 Открыть афишу",
            ),
        )
        return
    if command and command.args == "project":
        if not _approved(user):
            await _answer_unapproved(message, user, settings)
            return
        await message.answer(
            "💡 Проекты\n\nСоздавайте инициативы, дорабатывайте идеи и собирайте команду.",
            reply_markup=project_menu_keyboard(),
        )
        return
    if await try_handle_faq_payload(
        message,
        user,
        settings,
        state,
        command.args if command else None,
    ):
        return
    if await _try_event_attendance_from_deep_link(
        message, user, session, settings, command
    ):
        return
    if await _try_start_task_submission_from_deep_link(
        message, user, state, session, command
    ):
        return
    if await _try_start_activity_submission_from_deep_link(
        message, user, state, session, bot, settings, command
    ):
        return
    await _send_main_menu(message, user, settings, session=session)


@router.message(StateFilter("*"), Command("cancel"), F.chat.type == "private")
@router.message(StateFilter("*"), F.text.in_(CANCEL_TEXTS), F.chat.type == "private")
async def cancel_any(
    message: Message,
    user: User | None,
    settings: Settings,
    state: FSMContext,
    session: AsyncSession | None = None,
) -> None:
    await state.clear()
    if _approved(user):
        await message.answer("Текущее действие отменено. Выберите раздел в меню ниже.")
        await _send_main_menu(message, user, settings, session=session)
        return
    if user is None:
        await message.answer(texts.WELCOME, reply_markup=registration_keyboard())
        return
    await _answer_unapproved(message, user, settings)


@persistent_navigation_router.message(
    StateFilter("*"),
    F.text.in_(HELP_BUTTON_ALIASES),
    F.chat.type == "private",
)
async def rescue_help_button(
    message: Message,
    user: User | None,
    settings: Settings,
    state: FSMContext,
    session: AsyncSession | None = None,
) -> None:
    await state.clear()
    await send_help_hub(message, user, settings, session)


@persistent_navigation_router.message(
    StateFilter("*"),
    F.text.in_(MENU_BUTTONS),
    F.chat.type == "private",
)
async def rescue_menu_button(
    message: Message,
    user: User | None,
    settings: Settings,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    await state.clear()
    if not _approved(user):
        await _answer_unapproved(message, user, settings)
        return

    text = message.text or ""
    if text == "🔥 Открыть ЭРА":
        await _send_miniapp_entry(message, user, settings)
        return
    if text == "👤 Личный кабинет":
        await _send_personal_cabinet(message, user, session, settings)
        return
    if text == "📅 Афиша":
        await _send_event_list(message, user, session)
        return
    if text == "💡 Проекты":
        await message.answer(
            "💡 Проекты\n\nСоздавайте инициативы, дорабатывайте идеи и собирайте команду.",
            reply_markup=project_menu_keyboard(),
        )
        return
    if text == "⭐ Возможности":
        balance = await total_points(session, user.id)
        await message.answer(
            f"⭐ Возможности\n\nВаш баланс: {balance} баллов",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="⭐ Открыть возможности", callback_data="rewards:menu")],
                    [InlineKeyboardButton(text="← Главное меню", callback_data="menu:main")],
                ]
            ),
        )
        return
    if text in {"💬 Связь", "❓ Вопросы и связь"}:
        await message.answer(
            "❓ Вопросы и связь с ЭРА\n\nВыберите, что нужно сейчас.",
            reply_markup=contact_keyboard(),
        )
        return
    if text == "⚙️ Панель":
        if _has_admin_access(user):
            await message.answer(
                texts.ADMIN_PANEL_MOVED,
                reply_markup=open_app_button(settings.effective_miniapp_url),
            )
            return
        if user.role in PRIVILEGED_ROLES:
            await message.answer(
                texts.LEADER_PANEL_MOVED,
                reply_markup=open_app_button(settings.effective_miniapp_url),
            )
            return
        await message.answer(texts.NO_ACCESS)
        return
    await _send_main_menu(message, user, settings, session=session)
