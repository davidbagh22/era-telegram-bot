from __future__ import annotations

import logging
from datetime import datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.fsm.context import FSMContext
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import Task, TaskDelivery, TaskSubmission, User
from app.services.audit_service import audit
from app.services import leader_service, task_review_service
from app.services.leaders_workcenter_service import sync_one_card
from app.services.weekly_pulse_cycle_service import upsert_leader_membership
from app.services.leaders_topics_service import delivery_topic
from app.services.leaders_workspace import deadline_label
from app.services.notification_service import safe_send
from app.states.task import LeadersChatTaskStates
from app.keyboards.participant import open_app_button, open_page_button
from app.utils.constants import ApplicationStatus, TaskStatus
from app.utils.deep_links import miniapp_task_url

logger = logging.getLogger(__name__)
router = Router(name="leaders_chat_workcenter")


async def _refresh_leaders_card(session: AsyncSession, bot, settings: Settings, task: Task) -> bool:
    """Push Task row state into the Leaders chat card immediately.

    Lifecycle handlers used to rely only on the 1-minute scheduler, so the
    Telegram card lagged behind the shared DB. Failures here must not undo
    the Task mutation — the scheduler remains the backup path.
    """
    if bot is None or not settings.leaders_chat_id:
        return False
    try:
        await session.commit()
        await sync_one_card(session, bot, settings, task)
        await session.commit()
        return True
    except Exception:
        logger.exception("Leaders card refresh failed task=%s", getattr(task, "id", None))
        try:
            await session.rollback()
        except Exception:  # noqa: BLE001
            pass
        return False


async def _notify_assignee(
    session: AsyncSession,
    bot,
    task: Task,
    assignee: User,
    text: str,
    *,
    actor_id: int,
    decision: str,
    reply_to: Message | None,
) -> bool:
    """DM the assignee; on failure tell the leaders chat and write an audit row."""
    if await safe_send(bot, assignee.telegram_id, text):
        return True
    await audit(
        session,
        actor_id=actor_id,
        action="task.participant_notify_failed",
        entity_type="task",
        entity_id=task.id,
        new_value={"decision": decision, "assignee_id": assignee.id},
    )
    if reply_to is not None:
        try:
            await reply_to.reply(
                f"⚠️ Участнику не доставлено уведомление по задаче #{task.id}: "
                "бот не смог написать в личку. Свяжитесь с исполнителем вручную."
            )
        except TelegramAPIError:
            logger.exception("Could not warn leaders chat about undelivered task #%s", task.id)
    return False


@router.message(Command("team_tasks"), F.chat.type == "private")
async def team_tasks_shortcut(
    message: Message,
    user: User | None,
    settings: Settings,
    session: AsyncSession,
) -> None:
    """Private entry to the existing, permission-checked team task workflow."""
    if not message.from_user or not await _can_create(
        session, user, settings, message.from_user.id
    ):
        await message.answer("Выдавать поручения команде может руководство ЭРА.")
        return
    if not settings.effective_miniapp_url:
        await message.answer("Мини-приложение временно недоступно. В чате лидеров можно ответить /task на текст поручения.")
        return
    from aiogram.types import WebAppInfo
    from app.utils.deep_links import miniapp_path_url
    from app.services.authorization_service import is_full_admin
    url = miniapp_path_url(settings.effective_miniapp_url, "admin", {"adminSection": "team-tasks"})
    # The admin part is closed for heads without admin rights: they get the same list in the chat.
    button = (InlineKeyboardButton(text="Открыть поручения", web_app=WebAppInfo(url=url))
              if is_full_admin(user, settings, message.from_user.id)
              else InlineKeyboardButton(text="Открыть поручения", callback_data="wc:more"))
    await message.answer(
        "Поручения команде\n\nНажмите «Новая задача», укажите задачу, исполнителя и срок. "
        "Здесь же видно, что в работе, просрочено и ждёт вашей проверки.\n\n"
        "В чате лидеров можно ответить /task на сообщение с поручением.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]),
    )


def _is_active_member(status: str, is_member: bool | None = None) -> bool:
    return status in {"creator", "administrator", "member"} or (
        status == "restricted" and is_member is True
    )


def _mention(user: User) -> str:
    label = escape(f"{user.first_name} {user.last_name or ''}".strip())
    if user.username:
        return f"@{escape(user.username)}"
    return f'<a href="tg://user?id={user.telegram_id}">{label}</a>'


def _eligible_assignee(user: User | None) -> bool:
    return bool(
        user
        and user.application_status == ApplicationStatus.APPROVED
        and not user.is_archived
        and not user.is_blocked
    )


async def _can_create(session, user, settings, telegram_id):
    """Full admins and scoped creators (department/direction/executive) may create.

    Group /task is owned by this workcenter. Keep the same audience that the
    private leaders_workspace wizard used via can_create_any — do not require
    is_full_admin alone, or heads lose the Задачи topic flow.
    """
    from app.services.authorization_service import is_full_admin
    from app.services import leaders_workspace as work

    if not user or user.is_archived or user.is_blocked:
        return False
    if is_full_admin(user, settings, telegram_id or user.telegram_id):
        return True
    if session is None:
        return False
    return await work.can_create_any(session, user, settings)


@router.chat_member()
async def track_leaders_membership(
    event: ChatMemberUpdated,
    settings: Settings,
    session: AsyncSession,
) -> None:
    if not settings.leaders_chat_id or event.chat.id != settings.leaders_chat_id:
        return
    member = event.new_chat_member
    user = member.user
    status = member.status
    is_member = getattr(member, "is_member", None)
    await upsert_leader_membership(
        session,
        leader_chat_id=event.chat.id,
        telegram_user_id=user.id,
        membership_status=status,
        username=user.username,
        display_name=user.full_name,
        is_member=is_member,
    )


@router.message(CommandStart(deep_link=True, magic=F.args == "pulse_connect"), F.chat.type == "private")
async def connect_pulse_from_deep_link(
    message: Message,
    command: CommandStart,
    bot,
    settings: Settings,
    session: AsyncSession,
) -> None:
    """One-time self-sync for members already in Leaders when the feature launches."""
    payload = command.args or ""
    if not payload.startswith("pulse_connect") or not settings.leaders_chat_id or not message.from_user:
        return
    member = await bot.get_chat_member(settings.leaders_chat_id, message.from_user.id)
    if not _is_active_member(member.status, getattr(member, "is_member", None)):
        await message.answer("Подключить Пульс могут только участники чата «ЛИДЕРЫ».")
        return
    await upsert_leader_membership(
        session,
        leader_chat_id=settings.leaders_chat_id,
        telegram_user_id=message.from_user.id,
        membership_status=member.status,
        username=message.from_user.username,
        display_name=message.from_user.full_name,
        is_member=getattr(member, "is_member", None),
    )
    await message.answer(
        "Готово. Аккаунт связан с чатом «ЛИДЕРЫ». Откройте еженедельный опрос в приложении ЭРА.",
        reply_markup=open_page_button(
            settings.effective_miniapp_url, "pulse", "Открыть еженедельный опрос"
        ),
    )


@router.message(
    StateFilter(LeadersChatTaskStates),
    Command("cancel"),
    F.chat.type.in_({"group", "supergroup"}),
)
async def cancel_group_task_flow(message: Message, state: FSMContext) -> None:
    """Leave a half-finished /task, result, blocker or review step in the chat.

    The private-only /cancel never fired here, so a leader who walked away
    mid-flow stayed stuck: every later message was read as the next answer.
    """
    await state.clear()
    await message.reply("Отменено. Можно начать заново командой /task.")


@router.message(Command("era_chat"), F.chat.type.in_({"group", "supergroup"}))
async def register_department_topic(
    message: Message, user: User | None, settings: Settings, session: AsyncSession,
) -> None:
    """The private group/topic itself provides its verified Telegram identifiers."""
    from app.services import department_chats as chats

    if (not user or not message.from_user or user.telegram_id != message.from_user.id
            or message.sender_chat or not chats.authorized(user, settings)):
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isascii() or not parts[1].isdigit() or len(parts[1]) > 9:
        return
    topic = message.message_thread_id if message.is_topic_message else 0
    if message.chat.is_forum and not topic:
        return
    try:
        chat_id, title = await chats.verify(message.bot, message.chat.id, settings, from_command=True)
        await chats.bind(session, user, settings, int(parts[1]), chat_id, title, topic or 0)
    except chats.BindingError:
        # No administrative details or automatic replies in the destination.
        return


@router.message(Command("task"), F.chat.type.in_({"group", "supergroup"}))
async def begin_group_task(
    message: Message,
    state: FSMContext,
    user: User | None,
    settings: Settings,
    session: AsyncSession,
) -> None:
    if not settings.leaders_chat_id or message.chat.id != settings.leaders_chat_id:
        return
    if user is None and message.from_user:
        user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
    if user is None:
        await message.reply("Сначала войдите в ERA-бот и завершите регистрацию, затем повторите команду.")
        return
    if not await _can_create(
        session, user, settings, message.from_user.id if message.from_user else None
    ):
        await message.reply("Создавать задачи в рабочем чате могут только руководители.")
        return
    source = message.reply_to_message
    title = (source.text or source.caption or "").strip() if source else ""
    if not title:
        await message.reply("Ответьте командой /task на сообщение с поручением.")
        return
    try:
        task_thread_id = await delivery_topic(session, message.chat.id, "tasks")
    except ValueError:
        await message.reply("Тема «Задачи» ещё не настроена. Попросите администратора проверить привязку чата.")
        return
    # A /task reply from Пульс, Важно or General must never create a
    # workcenter task associated with the configured Задачи destination.
    # Both the command and its replied-to message must belong to that topic.
    # In a plain chat the only valid route is the unthreaded main feed.
    if (
        getattr(message, "message_thread_id", None) != task_thread_id
        or getattr(source, "message_thread_id", None) != task_thread_id
    ):
        await message.reply("Создавайте задачи ответом /task в теме «Задачи», а не в другой теме.")
        return
    await state.clear()
    await state.update_data(
        task_title=title[:255],
        task_description=title[:2000],
        task_chat_id=message.chat.id,
        task_thread_id=task_thread_id,
        task_reply_message_id=source.message_id,
        task_creator_id=user.id,
    )
    await state.set_state(LeadersChatTaskStates.assignee)
    await message.reply("Кому поручить? Отправьте @username или имя участника.")


async def _card_task(
    call: CallbackQuery,
    session: AsyncSession,
    settings: Settings,
) -> Task | None:
    message = call.message
    if (
        not settings.leaders_chat_id
        or message is None
        or message.chat.id != settings.leaders_chat_id
    ):
        return None
    task_id = None
    try:
        task_id = int((call.data or "").rsplit(":", 1)[-1])
    except (TypeError, ValueError):
        return None
    delivery = await session.scalar(
        select(TaskDelivery).where(
            TaskDelivery.task_id == task_id,
            TaskDelivery.chat_key == "leaders",
            TaskDelivery.chat_id == message.chat.id,
            TaskDelivery.telegram_message_id == message.message_id,
            TaskDelivery.status == "sent",
        )
    )
    return await session.get(Task, task_id) if delivery else None


@router.callback_query(F.data.regexp(r"^leaders_task:(start|submit|block|accept|return):\d+$"))
async def handle_leaders_task_card_action(
    call: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    user: User | None,
    event_from_user,
    bot,
) -> None:
    parts = (call.data or "").split(":")
    action = parts[1] if len(parts) >= 3 else ""
    task = await _card_task(call, session, settings)
    if task is None:
        await call.answer("Карточка задачи больше недоступна.", show_alert=True)
        return
    if action in {"start", "submit", "block"}:
        if not _eligible_assignee(user) or task.assignee_id != user.id:
            await call.answer("Это действие доступно исполнителю задачи.", show_alert=True)
            return
        if action == "start":
            if task.status not in {TaskStatus.NEW, TaskStatus.PUBLISHED}:
                await call.answer("Задача уже изменила статус.", show_alert=True)
                return
            task.status = TaskStatus.IN_PROGRESS
            await audit(
                session,
                actor_id=user.id,
                action="task.started_from_leaders_chat",
                entity_type="task",
                entity_id=task.id,
            )
            synced = await _refresh_leaders_card(session, bot, settings, task)
            await call.answer("Задача отмечена как начатая.")
            if call.message:
                suffix = "Карточка обновлена." if synced else "Статус сохранён; карточку обновит фоновая синхронизация."
                await call.message.reply(f"🟡 Принято. {suffix}")
            return
        if action == "submit":
            if task.status not in {TaskStatus.NEW, TaskStatus.PUBLISHED, TaskStatus.IN_PROGRESS}:
                await call.answer("Сейчас результат отправить нельзя.", show_alert=True)
                return
            await state.clear()
            await state.update_data(leaders_task_id=task.id, leaders_task_chat_id=call.message.chat.id)
            await state.set_state(LeadersChatTaskStates.result)
            await call.answer()
            await call.message.reply("Напишите результат выполнения одним сообщением.")
            return
        if task.status not in {TaskStatus.NEW, TaskStatus.PUBLISHED, TaskStatus.IN_PROGRESS}:
            await call.answer("Задача уже изменила статус.", show_alert=True)
            return
        await state.clear()
        await state.update_data(leaders_task_id=task.id, leaders_task_chat_id=call.message.chat.id)
        await state.set_state(LeadersChatTaskStates.blocker)
        await call.answer()
        await call.message.reply("Кратко опишите, что мешает и какая помощь нужна.")
        return

    if action in {"accept", "return"}:
        if task.status != TaskStatus.REVIEW:
            await call.answer("Результат больше не ожидает проверки.", show_alert=True)
            return
        if user is None or task.assignee_id == user.id:
            await call.answer('Результат должен проверить другой руководитель.',show_alert=True)
            return
        if not await _can_create(
            session, user, settings, event_from_user.id if event_from_user else None
        ):
            await call.answer("Проверять результаты могут только руководители.", show_alert=True)
            return
        if action == "return":
            await state.clear()
            await state.update_data(leaders_task_id=task.id, leaders_task_chat_id=call.message.chat.id)
            await state.set_state(LeadersChatTaskStates.review_comment)
            await call.answer()
            await call.message.reply("Напишите комментарий, что нужно доработать.")
            return
        submission = await session.scalar(
            select(TaskSubmission)
            .where(TaskSubmission.task_id == task.id, TaskSubmission.status == "pending")
            .order_by(TaskSubmission.id.desc())
        )
        assignee = await session.get(User, task.assignee_id) if task.assignee_id else None
        if submission is None or assignee is None:
            await call.answer("На проверке нет актуального результата.", show_alert=True)
            return
        if not await task_review_service.can_review_task(session, user, settings, task):
            await call.answer("Нет доступа к проверке этой работы.", show_alert=True)
            return
        result = await task_review_service.decide_submission(
            session,
            submission,
            task,
            assignee,
            action="approve",
            comment="",
            actor=user,
            settings=settings,
        )
        await _refresh_leaders_card(session, bot, settings, task)
        await call.answer("Результат принят. Баллы начислены по правилам ЭРА.")
        if result.participant_notice:
            await _notify_assignee(
                session, bot, task, assignee, result.participant_notice,
                actor_id=user.id, decision="approved", reply_to=call.message,
            )
        return
    await call.answer()


@router.message(LeadersChatTaskStates.result, F.chat.type.in_({"group", "supergroup"}))
async def save_leaders_task_result(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    user: User | None,
    bot=None,
) -> None:
    data = await state.get_data()
    if (
        not settings.leaders_chat_id
        or message.chat.id != settings.leaders_chat_id
        or data.get("leaders_task_chat_id") != message.chat.id
        or not _eligible_assignee(user)
    ):
        await state.clear()
        return
    task = await session.get(Task, data.get("leaders_task_id"))
    text = (message.text or message.caption or "").strip()
    if (
        task is None
        or task.assignee_id != user.id
        or task.status not in {TaskStatus.NEW, TaskStatus.PUBLISHED, TaskStatus.IN_PROGRESS}
        or not text
    ):
        await message.reply("Задача уже изменилась или результат пуст. Начните сдачу из актуальной карточки.")
        await state.clear()
        return
    previous = await session.scalar(
        select(TaskSubmission).where(
            TaskSubmission.task_id == task.id,
            TaskSubmission.user_id == user.id,
            TaskSubmission.status == "pending",
        )
    )
    if previous is None:
        session.add(TaskSubmission(task_id=task.id, user_id=user.id, text=text[:5000], status="pending"))
    else:
        previous.text = text[:5000]
    task.status = TaskStatus.REVIEW
    await audit(
        session,
        actor_id=user.id,
        action="task.submitted_from_leaders_chat",
        entity_type="task",
        entity_id=task.id,
    )
    await state.clear()
    synced = await _refresh_leaders_card(
        session, bot or getattr(message, "bot", None), settings, task
    )
    suffix = " Карточка обновлена." if synced else ""
    await message.reply(f"Результат задачи #{task.id} отправлен на проверку.{suffix}")


@router.message(LeadersChatTaskStates.blocker, F.chat.type.in_({"group", "supergroup"}))
async def save_leaders_task_blocker(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    user: User | None,
    bot=None,
) -> None:
    data = await state.get_data()
    task = await session.get(Task, data.get("leaders_task_id"))
    blocker = (message.text or "").strip()
    if (
        not settings.leaders_chat_id
        or message.chat.id != settings.leaders_chat_id
        or data.get("leaders_task_chat_id") != message.chat.id
        or not _eligible_assignee(user)
        or task is None
        or task.assignee_id != user.id
        or task.status not in {TaskStatus.NEW, TaskStatus.PUBLISHED, TaskStatus.IN_PROGRESS}
        or not blocker
    ):
        await state.clear()
        await message.reply("Не удалось сохранить блокер. Начните действие из карточки задачи.")
        return
    task.comment = blocker[:1000]
    if task.status in {TaskStatus.NEW, TaskStatus.PUBLISHED}:
        task.status = TaskStatus.IN_PROGRESS
    await audit(
        session,
        actor_id=user.id,
        action="task.blocker_reported_from_leaders_chat",
        entity_type="task",
        entity_id=task.id,
        new_value={"comment": task.comment},
    )
    await state.clear()
    await _refresh_leaders_card(
        session, bot or getattr(message, "bot", None), settings, task
    )
    await message.reply(f"Блокер по задаче #{task.id} сохранён и будет виден в админке.")


@router.message(LeadersChatTaskStates.review_comment, F.chat.type.in_({"group", "supergroup"}))
async def return_leaders_task_result(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    user: User | None,
    event_from_user,
    bot,
) -> None:
    data = await state.get_data()
    if not await _can_create(
        session, user, settings, event_from_user.id if event_from_user else None
    ):
        await state.clear()
        return
    if (
        not settings.leaders_chat_id
        or message.chat.id != settings.leaders_chat_id
        or data.get("leaders_task_chat_id") != message.chat.id
    ):
        await state.clear()
        return
    task = await session.get(Task, data.get("leaders_task_id"))
    submission = await session.scalar(
        select(TaskSubmission)
        .where(
            TaskSubmission.task_id == data.get("leaders_task_id"),
            TaskSubmission.status == "pending",
        )
        .order_by(TaskSubmission.id.desc())
    )
    assignee = await session.get(User, task.assignee_id) if task and task.assignee_id else None
    comment = (message.text or "").strip()
    if (
        task is None or task.status != TaskStatus.REVIEW
        or submission is None or assignee is None or not comment
    ):
        await state.clear()
        await message.reply("Не удалось вернуть результат. Проверьте задачу и отправьте комментарий снова.")
        return
    if not await task_review_service.can_review_task(session, user, settings, task):
        await message.reply("Нет доступа к проверке этой работы.")
        return
    result = await task_review_service.decide_submission(
        session,
        submission,
        task,
        assignee,
        action="revision",
        comment=comment[:2000],
        actor=user,
        settings=settings,
    )
    await audit(
        session,
        actor_id=user.id,
        action="task.result_returned_from_leaders_chat",
        entity_type="task",
        entity_id=task.id,
    )
    if result.participant_notice:
        await _notify_assignee(
            session, bot, task, assignee, result.participant_notice,
            actor_id=user.id, decision="revision", reply_to=message,
        )
    await state.clear()
    synced = await _refresh_leaders_card(session, bot, settings, task)
    suffix = " Карточка обновлена." if synced else ""
    await message.reply(f"Задача #{task.id} возвращена исполнителю на доработку.{suffix}")


@router.message(LeadersChatTaskStates.assignee, F.chat.type.in_({"group", "supergroup"}))
async def find_group_task_assignee(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    user: User | None,
    event_from_user,
) -> None:
    if not settings.leaders_chat_id or message.chat.id != settings.leaders_chat_id:
        return
    if not await _can_create(
        session, user, settings, event_from_user.id if event_from_user else None
    ):
        await state.clear()
        return
    query = (message.text or "").strip().lstrip("@").lower()
    if not query:
        await message.reply("Укажите @username или имя участника.")
        return
    filters = [User.first_name.ilike(f"%{query}%"), User.last_name.ilike(f"%{query}%")]
    if query.isdigit():
        filters.append(User.telegram_id == int(query))
    if "@" in (message.text or "") or " " not in query:
        filters.append(User.username.ilike(query))
    users = list(
        (
            await session.scalars(
                select(User)
                .where(
                    User.application_status == ApplicationStatus.APPROVED,
                    User.is_blocked.is_(False),
                    User.is_archived.is_(False),
                    or_(*filters),
                )
                .order_by(User.first_name)
                .limit(8)
            )
        ).all()
    )
    if not users:
        await message.reply("Не нашёл участника. Проверьте username или имя.")
        return
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{item.first_name} {item.last_name or ''}".strip(),
                    callback_data=f"leaders_task:assign:{item.id}",
                )
            ]
            for item in users
        ]
    )
    await message.reply("Выберите исполнителя:", reply_markup=keyboard)


@router.callback_query(F.data.startswith("leaders_task:assign:"))
async def choose_group_task_assignee(
    call: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    user: User | None,
    event_from_user,
) -> None:
    await call.answer()
    if not settings.leaders_chat_id or not call.message or call.message.chat.id != settings.leaders_chat_id:
        return
    if await state.get_state() != LeadersChatTaskStates.assignee.state:
        return
    if not await _can_create(
        session, user, settings, event_from_user.id if event_from_user else None
    ):
        await state.clear()
        return
    data = await state.get_data()
    if data.get("task_creator_id") != getattr(user, "id", None):
        await state.clear()
        return
    try:
        assignee_id = int(call.data.rsplit(":", 1)[-1])
    except (TypeError, ValueError):
        return
    assignee = await session.get(User, assignee_id)
    if not _eligible_assignee(assignee):
        await call.message.answer("Участник больше недоступен. Выберите другого исполнителя.")
        return
    await state.update_data(task_assignee_id=assignee.id)
    await state.set_state(LeadersChatTaskStates.deadline)
    await call.message.answer("Укажите срок в формате ДД.ММ.ГГГГ ЧЧ:ММ.")


@router.message(LeadersChatTaskStates.deadline, F.chat.type.in_({"group", "supergroup"}))
async def finish_group_task(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    user: User | None,
    bot,
) -> None:
    if not settings.leaders_chat_id or message.chat.id != settings.leaders_chat_id:
        return
    if not await _can_create(
        session, user, settings, message.from_user.id if message.from_user else None
    ):
        await state.clear()
        return
    data = await state.get_data()
    if data.get("task_creator_id") != getattr(user, "id", None):
        await state.clear()
        return
    try:
        deadline = datetime.strptime(message.text or "", "%d.%m.%Y %H:%M").replace(
            tzinfo=ZoneInfo(settings.timezone)
        )
    except ValueError:
        await message.reply("Проверьте формат: ДД.ММ.ГГГГ ЧЧ:ММ.")
        return
    if deadline <= datetime.now(ZoneInfo(settings.timezone)):
        await message.reply("Срок уже прошёл. Укажите будущую дату и время.")
        return
    creator = await session.get(User, data.get("task_creator_id"))
    assignee = await session.get(User, data.get("task_assignee_id"))
    if creator is None or not _eligible_assignee(assignee):
        await state.clear()
        await message.reply("Автор или исполнитель больше недоступен. Создайте задачу заново.")
        return
    try:
        task_thread_id = await delivery_topic(session, message.chat.id, "tasks")
    except ValueError:
        await message.reply("Тема «Задачи» ещё не настроена. Попросите администратора проверить привязку чата.")
        return
    # Same Task row + scope rules as Mini App / bot panel create_assigned_task.
    try:
        department_id, direction_id = await leader_service._creation_scope(
            session, creator, settings=settings, assignee=assignee
        )
    except PermissionError as exc:
        await state.clear()
        await message.reply(str(exc))
        return
    task = Task(
        title=data["task_title"],
        description=data["task_description"],
        department_id=department_id,
        direction_id=direction_id,
        assignee_id=assignee.id,
        creator_id=creator.id,
        deadline=deadline,
        remind_at=deadline - timedelta(hours=24),
        points=80,
        task_type="private",
    )
    session.add(task)
    await session.flush()
    delivery = TaskDelivery(
        task_id=task.id,
        chat_key="leaders",
        chat_id=data["task_chat_id"],
        message_thread_id=task_thread_id,
        status="pending",
        reminder_count=0,
        remind_at=deadline - timedelta(hours=24),
    )
    session.add(delivery)
    await audit(
        session,
        actor_id=creator.id,
        action="task.created_from_leaders_chat",
        entity_type="task",
        entity_id=task.id,
        new_value={"chat_id": data["task_chat_id"], "delivery_status": "pending"},
    )
    # Commit the task and its delivery row BEFORE calling Telegram. The shared
    # card synchronizer claims a durable notification key before sending.
    await session.commit()
    task_id = task.id
    await state.clear()
    miniapp_url = settings.effective_miniapp_url or ""
    keyboard = open_app_button(miniapp_task_url(miniapp_url, task.id)) if miniapp_url else None
    await safe_send(
        bot,
        assignee.telegram_id,
        f"У Вас новая задача ЭРА.\n\n{task.title}\n{task.description}\n\n"
        f"Дедлайн: {deadline_label(task.deadline, '%d.%m.%Y %H:%M')}",
        keyboard,
    )
    try:
        await sync_one_card(session, bot, settings, task)
        await session.commit()
    except Exception:  # noqa: BLE001
        # The Telegram result may be unknown. Never retry a direct send here.
        await session.rollback()
        await message.reply(
            f"Задача #{task_id} сохранена. Статус доставки неясен; "
            "проверьте карточку перед повторной отправкой."
        )
        return
    if delivery.status == "sent" and delivery.telegram_message_id:
        suffix = "Карточка опубликована в рабочем чате."
    elif delivery.status == "review_required":
        suffix = "Доставка требует проверки, чтобы не создать дубликат."
    else:
        suffix = "Задача сохранена, но карточку пока не удалось отправить."
    await message.reply(f"Задача #{task_id} создана. Исполнитель: {_mention(assignee)}. {suffix}")
