from __future__ import annotations

import logging
from html import escape

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select

from app.config import Settings
from app.database.models import Task, TaskDelivery, TaskParticipant, User
from app.utils.constants import TaskStatus
from app.services.leaders_workspace import TERMINAL, meta, deadline_label, task_team

logger = logging.getLogger(__name__)

STATUS_LABELS = {
    TaskStatus.NEW: "⚪ Новая",
    TaskStatus.PUBLISHED: "⚪ Новая",
    TaskStatus.IN_PROGRESS: "🟡 В работе",
    TaskStatus.REVIEW: "🔵 На проверке",
    TaskStatus.COMPLETED: "🟢 Выполнено",
    TaskStatus.OVERDUE: "🔴 Просрочено",
    TaskStatus.CANCELLED: "⚫ Отменена",
}


def _user_mention(user: User) -> str:
    if user.username:
        return f"@{escape(user.username)}"
    name = escape(f"{user.first_name} {user.last_name or ''}".strip())
    return f'<a href="tg://user?id={user.telegram_id}">{name}</a>'


def card_snapshot(
    task: Task,
    assignee: User | None,
    *,
    team: list[tuple[TaskParticipant, User]] | None = None,
) -> dict:
    team_snap = [
        {
            "user_id": u.id,
            "name": f"{u.first_name} {u.last_name or ''}".strip(),
            "status": p.status,
        }
        for p, u in (team or [])
        if p.status in {"joined", "invited", "declined"}
    ]
    return {
        "version": 3,
        "meta": meta(task),
        "title": task.title,
        "assignee_id": task.assignee_id,
        "assignee_name": (
            f"{assignee.first_name} {assignee.last_name or ''}".strip() if assignee else None
        ),
        "team": team_snap,
        "deadline": (task.deadline.isoformat() if task.deadline else "") if task.deadline else None,
        "status": str(task.status),
        "comment": task.comment,
    }


def render_task_card(
    task: Task,
    assignee: User | None,
    *,
    team: list[tuple[TaskParticipant, User]] | None = None,
    chat_id: int | None = None,
) -> str:
    m = meta(task)
    if assignee:
        mention = _user_mention(assignee)
        if m.get("responsible_confirmed") is False:
            mention += " (ждёт подтверждения)"
    else:
        mention = "Не назначен"
    deadline = deadline_label(task.deadline)
    status_label = (
        "🚧 Нужна помощь"
        if m.get("blocked")
        else (
            "🔵 Предложена"
            if task.status in {TaskStatus.NEW, TaskStatus.PUBLISHED}
            and task.assignee_id
            and m.get("accepted") is False
            else STATUS_LABELS.get(task.status, escape(str(task.status)))
        )
    )
    lines = [
        f"{'🔥' if m.get('priority') == 'urgent' else '✅'} <b>Задача ЭРА · #{task.id}</b>",
        "",
        f"<b>{escape(task.title)}</b>",
        "",
        f"Ответственный: {mention}",
        f"Срок: {deadline}",
        f"Статус: {status_label}",
    ]
    joined = [u for p, u in (team or []) if p.status == "joined"]
    invited = [u for p, u in (team or []) if p.status == "invited"]
    if joined:
        names = ", ".join(_user_mention(u) for u in joined[:8])
        extra = f" +{len(joined) - 8}" if len(joined) > 8 else ""
        lines.append(f"Команда ({len(joined)}): {names}{extra}")
    if invited:
        inv_names = ", ".join(_user_mention(u) for u in invited[:6])
        lines.append(f"Ждут ответа ({len(invited)}): {inv_names}")
    materials = m.get("materials") or []
    if materials:
        lines.append(f"Материалы: {len(materials)}")
    topic_thread = m.get("working_topic_thread_id")
    if topic_thread and chat_id and str(chat_id).startswith("-100"):
        topic_state = " (закрыта)" if m.get("working_topic_closed") else ""
        lines.append(f'Обсуждение: <a href="https://t.me/c/{str(chat_id)[4:]}/{topic_thread}">открыть тему</a>{topic_state}')
    if task.comment:
        lines.extend(["", f"⚠️ Комментарий: {escape(task.comment[:700])}"])
    return "\n".join(lines)


def task_card_keyboard(
    task: Task,
    settings: Settings,
    *,
    has_invites: bool = False,
) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="Подробнее", callback_data=f"wc:details:{task.id}"),
             InlineKeyboardButton(text="Действия", callback_data=f"wc:actions:{task.id}")]]
    if task.status not in TERMINAL:
        if has_invites or (task.assignee_id and meta(task).get("accepted") is False):
            rows.append([
                InlineKeyboardButton(text="✅ Принимаю", callback_data=f"wc:invite_accept:{task.id}"),
                InlineKeyboardButton(text="✖ Не смогу", callback_data=f"wc:invite_decline:{task.id}"),
            ])
        rows.append([InlineKeyboardButton(text="✋ Беру", callback_data=f"wc:join:{task.id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def sync_one_card(session, bot, settings, task):
    delivery = await session.scalar(select(TaskDelivery).where(TaskDelivery.task_id == task.id,
        TaskDelivery.chat_key == "leaders", TaskDelivery.chat_id == settings.leaders_chat_id).with_for_update())
    if delivery is None:
        return
    # A previous Telegram send may have succeeded despite a lost response.
    # Review the original message instead of attempting a new send.
    if delivery.status == "review_required" and not delivery.telegram_message_id:
        return
    from app.services.leaders_topics_service import delivery_topic
    from datetime import datetime, timezone
    assignee = await session.get(User, task.assignee_id) if task.assignee_id else None
    team = await task_team(session, task.id)
    has_invites = any(p.status == "invited" for p, _ in team)
    snapshot = card_snapshot(task, assignee, team=team)
    stored=delivery.last_card_snapshot or {}
    content=stored.get('content',stored)
    generation=stored.get('generation',0)
    if delivery.telegram_message_id and content == snapshot:
        return
    try:
        if delivery.telegram_message_id:
            await bot.edit_message_text(chat_id=delivery.chat_id, message_id=delivery.telegram_message_id,
                text=render_task_card(task, assignee, team=team, chat_id=delivery.chat_id),
                reply_markup=task_card_keyboard(task, settings, has_invites=has_invites), parse_mode="HTML")
        else:
            try:
                thread_id = await delivery_topic(session, delivery.chat_id, 'tasks')
            except ValueError as exc:
                # Never send into the default topic if forum configuration is
                # missing, corrupt or contradictory. Keep delivery pending.
                delivery.error = str(exc)
                return
            from app.services.notification_service import safe_send_once
            from aiogram.types import InlineKeyboardMarkup
            text=stored.get('initial_text') or render_task_card(task, assignee, team=team, chat_id=delivery.chat_id)
            markup=stored.get('initial_markup')
            keyboard=InlineKeyboardMarkup.model_validate(markup) if markup else task_card_keyboard(task, settings, has_invites=has_invites)
            delivery.last_card_snapshot={'content':content,'generation':generation,'initial_text':text,
                'initial_markup':keyboard.model_dump(mode='json'),
                'initial_snapshot':stored.get('initial_snapshot',snapshot)}
            await session.commit()
            sent=await safe_send_once(bot,settings,delivery.chat_id,text,
                delivery_key=f'leaders-card:{delivery.id}:{generation}',notification_type='leaders_task_card',
                message_thread_id=thread_id,reply_markup=keyboard,parse_mode='HTML')
            if not sent.sent:
                delivery.status='review_required' if sent.status in {'uncertain','conflict'} else 'pending'
                delivery.error=sent.error_code or sent.status
                return
            if not sent.message_id:
                delivery.status='review_required'
                delivery.error='missing_message_id'
                return
            snapshot=delivery.last_card_snapshot['initial_snapshot']
            delivery.telegram_message_id=sent.message_id
            delivery.message_thread_id=thread_id
            delivery.sent_at=datetime.now(timezone.utc)
        delivery.status="sent"
        delivery.last_card_snapshot={'content':snapshot,'generation':generation}
        delivery.error=None
    except TelegramAPIError as exc:
        if "message is not modified" in str(exc).lower():
            delivery.last_card_snapshot={'content':snapshot,'generation':generation}
            delivery.error=None
        else:
            delivery.error=str(exc)[:1000]
            if "message to edit not found" in str(exc).lower():
                delivery.telegram_message_id=None
                delivery.last_card_snapshot={'content':{},'generation':generation+1}
                delivery.status="pending"
            logger.warning("Leaders card sync failed task=%s: %s",task.id,exc)


async def sync_leaders_task_cards(bot: Bot, settings: Settings, session_factory) -> None:
    if not settings.leaders_chat_id:
        return
    async with session_factory() as session:
        tasks = (await session.scalars(select(Task).join(TaskDelivery,TaskDelivery.task_id == Task.id).where(
            TaskDelivery.chat_key=="leaders", TaskDelivery.chat_id==settings.leaders_chat_id))).unique().all()
        for task in tasks:
            await sync_one_card(session,bot,settings,task)
            await session.commit()
