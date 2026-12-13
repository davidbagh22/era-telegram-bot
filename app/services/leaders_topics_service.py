"""Durable setup for the explicitly bound Leaders forum, never the general chat."""
from __future__ import annotations

import json
import logging

from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select

from app.database.models import AppSetting

logger = logging.getLogger(__name__)
TOPICS = {
    "tasks": ("✅ Задачи", "Здесь фиксируем поручения и результаты. Ответьте /task на сообщение с поручением: бот спросит исполнителя и срок. Статус задачи связан с ЭРА."),
    "pulse": ("📊 Пульс", "Здесь собираем итоги недели. Ответы и личные напоминания доступны участникам чата ЛИДЕРЫ. В чате показываем общий прогресс; личные ответы доступны только автору и администрации."),
    "important": ("📢 Важно", "Здесь размещаем важные объявления и решения для команды. Обсуждения остаются в общей теме, поручения — в Задачах, итоги недели — в Пульсе."),
}

# Stable substrings of pinned forum panels. Used by /leaders_repair so a reply
# to a task card (also from the bot, same thread) is not mistaken for the panel.
PANEL_SIGNATURES = {
    "tasks": "РАБОЧИЙ ЦЕНТР ЭРА",
    "important": "ВАЖНЫЕ ОПОВЕЩЕНИЯ",
    "pulse": "итоги недели",
}


def is_leaders_panel_message(key: str, text: str | None) -> bool:
    """True when reply text looks like the durable Leaders panel for this key."""
    marker = PANEL_SIGNATURES.get(key)
    if not marker or not isinstance(text, str):
        return False
    return marker.casefold() in text.casefold()


async def _try_pin_panel(bot, chat_id: int, message_id: int) -> bool:
    """Pin a Leaders panel once; treat already-pinned as success.

    Explicit Telegram rejections/rate limits return False so setup can stay
    ready and retry later without wiping topic receipts. Uncertain network
    errors still propagate to the outer fail-closed handler.
    """
    try:
        await bot.pin_chat_message(chat_id, message_id, disable_notification=True)
        return True
    except TelegramBadRequest as exc:
        from app.utils.telegram_pin import telegram_already_pinned

        if telegram_already_pinned(exc):
            return True
        logger.warning("Leaders panel pin rejected chat_id=%s", chat_id)
        return False
    except TelegramRetryAfter:
        logger.warning("Leaders panel pin rate-limited chat_id=%s", chat_id)
        return False


def _topic_data(row) -> dict:
    """Treat damaged or unexpected stored settings as unconfigured, never as a thread."""
    if row is None:
        return {}
    try:
        data = json.loads(row.value) if isinstance(row.value, str) else row.value
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _forum_panel_receipt_is_unsafe(data: dict) -> bool:
    """An explicit but unconfirmed panel receipt must not authorize routing.

    Legacy thread-only records remain readable until reconciled; once a
    receipt is present, it must be a complete confirmed Telegram message.
    """
    panel_id = data.get("message_id")
    state = data.get("message_state")
    if panel_id is None and state is None:
        return False
    return state != "sent" or type(panel_id) is not int or panel_id <= 0


def panel_repair_guidance(key: str) -> str:
    """Tell operators how to confirm an existing panel without posting a duplicate.

    Auto-sending a replacement panel is intentionally forbidden: Telegram may
    already hold the card after a timeout. Recovery is reply-based repair only.
    """
    label = TOPICS.get(key, ("тема",))[0]
    marker = PANEL_SIGNATURES.get(key, "панель")
    return (
        f"Долгое нажатие на закреплённую панель «{marker}» в теме «{label}» → Ответить → "
        f"/leaders_repair {key}, затем повторите отправку в Mini App. "
        "Не отвечайте на карточку поручения; новую панель не создавайте."
    )


async def _has_duplicate_thread_route(session, chat_id: int, key: str, thread_id: int) -> bool:
    """Never route into a thread claimed by another Leaders destination."""
    other_keys = [
        f"leaders_forum:{chat_id}:{other}"
        for other in TOPICS if other != key
    ]
    rows = (await session.scalars(
        select(AppSetting).where(AppSetting.key.in_(other_keys))
    )).all()
    for row in rows:
        other_thread = _topic_data(row).get("thread_id")
        if type(other_thread) is int and other_thread == thread_id:
            return True
    return False


async def _has_duplicate_panel_route(session, chat_id: int, key: str, message_id: int) -> bool:
    """A panel message claimed by two destinations cannot verify either route.

    Setup validates all panel receipts before making Telegram writes, but
    delivery must independently fail closed if settings change afterwards.
    """
    other_keys = [
        f"leaders_forum:{chat_id}:{other}"
        for other in TOPICS if other != key
    ]
    rows = (await session.scalars(
        select(AppSetting).where(AppSetting.key.in_(other_keys))
    )).all()
    for row in rows:
        other_id = _topic_data(row).get("message_id")
        if type(other_id) is int and other_id == message_id:
            return True
    return False


async def topic_id(session, chat_id: int, key: str) -> int | None:
    row = await session.scalar(select(AppSetting).where(AppSetting.key == f"leaders_forum:{chat_id}:{key}"))
    data = _topic_data(row)
    thread_id = data.get('thread_id')
    if (data.get('mode') not in (None, 'forum') or data.get('thread_state') not in (None, 'ready')
            or type(thread_id) is not int or thread_id <= 0):
        return None
    if _forum_panel_receipt_is_unsafe(data):
        return None
    if await _has_duplicate_thread_route(session, chat_id, key, thread_id):
        return None
    panel_id = data.get("message_id")
    if type(panel_id) is int and await _has_duplicate_panel_route(session, chat_id, key, panel_id):
        return None
    return thread_id


async def delivery_topic(session, chat_id, key):
    """Fail closed unless an explicit plain mode or a valid forum thread is saved."""
    row = await session.scalar(select(AppSetting).where(AppSetting.key == f'leaders_forum:{chat_id}:{key}'))
    data = _topic_data(row)
    mode = data.get('mode')
    if mode == 'plain':
        # A leftover forum creation marker is not a valid plain-chat route.
        # The secondary routes must never carry a panel receipt either.
        if data.get('thread_id') is not None or data.get('thread_state') is not None:
            raise ValueError('Настройки чата лидеров противоречат друг другу. Проверьте темы.')
        if key != 'tasks' and (
            data.get('message_id') is not None or data.get('message_state') is not None
        ):
            raise ValueError('Настройки чата лидеров противоречат друг другу. Проверьте темы.')
        # Plain-chat secondary destinations share the main feed with Tasks.
        # Do not deliver important notices or Pulse reminders if the Tasks
        # panel is missing/uncertain: a saved secondary mode alone does not
        # prove that this chat was fully reconciled.
        primary = data
        if key != 'tasks':
            primary_row = await session.scalar(select(AppSetting).where(
                AppSetting.key == f'leaders_forum:{chat_id}:tasks'
            ))
            primary = _topic_data(primary_row)
            if (primary.get('mode') != 'plain'
                    or primary.get('thread_id') is not None
                    or primary.get('thread_state') is not None):
                raise ValueError('Панель задач в обычном чате не подтверждена. Требуется ручная сверка.')
        message_id = primary.get('message_id')
        if (type(message_id) is not int or message_id <= 0
                or primary.get('message_state') != 'sent'):
            raise ValueError(
                'Панель задач в обычном чате не подтверждена. Требуется ручная сверка. '
                'Проверьте /leaders_diag; не отправляйте новую панель повторно.'
            )
        return None
    # An unknown persisted mode is not proof that the saved thread belongs
    # to this forum. Never route a task into a potentially unrelated topic.
    if mode not in (None, 'forum'):
        raise ValueError('Режим темы лидеров повреждён. Требуется ручная сверка.')
    # A plausible thread ID is not proof of successful creation while a
    # durable creating/failed marker is present. Never route into it.
    if data.get('thread_state') not in (None, 'ready'):
        raise ValueError('Создание темы не подтверждено. Требуется ручная сверка.')
    thread_id = data.get('thread_id')
    if type(thread_id) is not int or thread_id <= 0:
        raise ValueError(
            'Рабочая тема не настроена. Проверьте привязку чата лидеров '
            '(/bind leaders в отдельной супергруппе-форуме).'
        )
    if _forum_panel_receipt_is_unsafe(data):
        raise ValueError(
            'Панель темы лидеров не подтверждена. Требуется ручная сверка. '
            + panel_repair_guidance(key)
        )
    # Duplicate saved routes cannot be healed by /leaders_repair: that command
    # refuses any destination claimed by another Leaders key. Operators must
    # reconcile the conflicting AppSetting rows (via /leaders_diag), not retry.
    if await _has_duplicate_thread_route(session, chat_id, key, thread_id):
        raise ValueError(
            'Темы лидеров используют одинаковый thread_id. Требуется ручная сверка. '
            'Проверьте /leaders_diag и устраните конфликт сохранённых маршрутов; '
            '/leaders_repair здесь не поможет.'
        )
    panel_id = data.get('message_id')
    if type(panel_id) is int and await _has_duplicate_panel_route(session, chat_id, key, panel_id):
        raise ValueError(
            'Темы лидеров используют одинаковый message_id панели. Требуется ручная сверка. '
            'Проверьте /leaders_diag и устраните конфликт сохранённых маршрутов; '
            '/leaders_repair здесь не поможет.'
        )
    return thread_id


async def panel(session, chat_id, key, username):
    from app.database.models import Task, TaskDelivery
    from app.services.leaders_workspace import meta, TERMINAL
    if key == "tasks":
        tasks = (await session.scalars(select(Task).join(TaskDelivery,TaskDelivery.task_id == Task.id).where(
            TaskDelivery.chat_key == "leaders",TaskDelivery.chat_id == chat_id))).unique().all()
        active=[t for t in tasks if t.status not in TERMINAL]
        text=(f"⚙️ РАБОЧИЙ ЦЕНТР ЭРА\n\nАктивных: {len(active)} · Свободных: {sum(t.assignee_id is None for t in active)}"
              f"\nНа проверке: {sum(t.status == 'review' for t in active)} · Блокеров: {sum(bool(meta(t).get('blocked')) for t in active)}")
        rows=[[('➕ Дать задачу','wc:new'),('👤 Мои задачи','wc:list:mine')],
              [('📋 Активные','wc:list:active'),('🟢 Свободные','wc:list:free')],
              [('🔥 Срочные','wc:list:urgent'),('🚧 Блокеры','wc:list:block')],
              [('📢 Сообщение команде','lc:new')]]
    elif key == "important":
        text="📢 ВАЖНЫЕ ОПОВЕЩЕНИЯ\nСообщения и решения для всей команды."
        rows=[[('📣 Сообщение команде','lc:new')]]
    else:
        return TOPICS[key][1], InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
            text="Заполнить / подключить Пульс", url=f"https://t.me/{username}?start=pulse_connect")]]) if username else None
    return text, InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t,callback_data=d) for t,d in row] for row in rows])


async def setup_leaders_topics(bot, settings, session_factory) -> dict:
    chat_id = settings.leaders_chat_id
    if not chat_id or chat_id == settings.general_chat_id:
        return {"status": "not_configured"}
    async with session_factory() as session:
        try:
            chat = await bot.get_chat(chat_id)
            me = await bot.get_me()
            member = await bot.get_chat_member(chat_id, me.id)
            # A previously valid binding can lose its permissions or be changed
            # to a different Telegram chat type after /bind leaders.
            # Never create topics or send panels before revalidating the live chat.
            if chat.type not in {"group", "supergroup"}:
                return {"status": "invalid_chat_type", "chat_id": chat_id}
            if member.status not in {"administrator", "creator"}:
                return {"status": "missing_admin_rights", "chat_id": chat_id}
            if not chat.is_forum:
                existing=await session.scalar(select(AppSetting).where(AppSetting.key==f'leaders_forum:{chat_id}:tasks'))
                data = _topic_data(existing)
                if data.get('thread_id'):
                    return {'status':'forum_disabled','chat_id':chat_id}
                if existing is not None:
                    # A legacy, damaged or uncertain panel record may already
                    # correspond to a Telegram message. Never post a replacement
                    # into the group's main feed without manual reconciliation.
                    message_id = data.get('message_id')
                    if (
                        data.get('mode') != 'plain'
                        or data.get('thread_id') is not None
                        or data.get('thread_state') is not None
                        or type(message_id) is not int
                        or message_id <= 0
                        or data.get('message_state') != 'sent'
                    ):
                        return {'status':'panel_needs_review','chat_id':chat_id}
                # Validate *all* saved plain-mode routes before editing or
                # publishing the tasks panel. A legacy forum route for pulse or
                # important must not survive unnoticed in a non-forum chat.
                for other_key in ('important', 'pulse'):
                    other_row = await session.scalar(select(AppSetting).where(
                        AppSetting.key == f'leaders_forum:{chat_id}:{other_key}'
                    ))
                    if other_row is not None:
                        other_data = _topic_data(other_row)
                        if (
                            other_data.get('mode') != 'plain'
                            or other_data.get('thread_id') is not None
                            or other_data.get('thread_state') is not None
                            or other_data.get('message_id') is not None
                            or other_data.get('message_state') is not None
                        ):
                            return {
                                'status': 'topic_needs_review',
                                'chat_id': chat_id,
                                'topic': other_key,
                            }
                text,keyboard=await panel(session,chat_id,'tasks',me.username)
                snapshot = {"text": text, "keyboard": keyboard.model_dump(mode="json") if keyboard else None}
                if not data.get('message_id'):
                    if existing is None:
                        existing=AppSetting(key=f'leaders_forum:{chat_id}:tasks',value='{}')
                        session.add(existing)
                    existing.value=json.dumps({'mode':'plain','thread_id':None,'message_state':'sending'})
                    await session.commit()
                    try:
                        sent=await bot.send_message(chat_id,text,reply_markup=keyboard)
                    except Exception:
                        existing.value=json.dumps({'mode':'plain','thread_id':None,'message_state':'uncertain'})
                        await session.commit()
                        raise
                    # Telegram may return a malformed message object even if a
                    # panel was published. Keep the durable sending marker and
                    # require reconciliation rather than retrying the send.
                    message_id = getattr(sent, 'message_id', None)
                    if type(message_id) is not int or message_id <= 0:
                        return {'status': 'panel_needs_review', 'chat_id': chat_id}
                    data={'mode':'plain','thread_id':None,'message_id':message_id,'message_state':'sent',
                          'panel':snapshot}
                elif data.get('panel') != snapshot:
                    # A confirmed panel with unchanged content needs no Telegram
                    # edit on the next five-minute reconciliation pass.
                    try:
                        await bot.edit_message_text(chat_id=chat_id,message_id=data['message_id'],text=text,reply_markup=keyboard)
                    except Exception as exc:
                        if 'message is not modified' not in str(exc).lower(): raise
                    # Legacy receipts without a snapshot are reconciled once.
                    data['panel'] = snapshot
                existing.value=json.dumps(data)
                for key in ('important','pulse'):
                    row=await session.scalar(select(AppSetting).where(AppSetting.key==f'leaders_forum:{chat_id}:{key}'))
                    if row is None: session.add(AppSetting(key=f'leaders_forum:{chat_id}:{key}',value=json.dumps({'mode':'plain','thread_id':None})))
                await session.commit()
                if getattr(member,'can_pin_messages',False) and not data.get('pinned'):
                    if await _try_pin_panel(bot, chat_id, data['message_id']):
                        existing.value=json.dumps({**data,'pinned':True})
                        await session.commit()
                return {'status':'ready_plain','chat_id':chat_id}
            if not getattr(member, 'can_manage_topics', False):
                return {'status': 'missing_manage_topics', 'chat_id': chat_id}
            # Reconcile every existing forum route before touching *any*
            # topic. Otherwise a damaged later route could be discovered only
            # after we have created a topic or published/edited an earlier panel.
            seen_threads = set()
            seen_messages = set()
            for key in TOPICS:
                saved = await session.scalar(select(AppSetting).where(
                    AppSetting.key == f"leaders_forum:{chat_id}:{key}"
                ))
                if saved is None:
                    continue
                saved_data = _topic_data(saved)
                saved_thread = saved_data.get("thread_id")
                if (
                    saved_data.get("mode") not in (None, "forum")
                    or saved_data.get("thread_state") not in (None, "ready")
                    or type(saved_thread) is not int
                    or saved_thread <= 0
                ):
                    return {"status": "topic_needs_review", "chat_id": chat_id, "topic": key}
                saved_message = saved_data.get("message_id")
                if (
                    type(saved_message) is not int
                    or saved_message <= 0
                    or saved_data.get("message_state") != "sent"
                ):
                    return {"status": "panel_needs_review", "chat_id": chat_id, "topic": key}
                # Telegram thread and message IDs must be unique within a chat.
                # Two routes pointing to the same destination could silently
                # mix tasks, pulse updates and important announcements.
                if saved_thread in seen_threads:
                    return {"status": "topic_needs_review", "chat_id": chat_id, "topic": key}
                if saved_message in seen_messages:
                    return {"status": "panel_needs_review", "chat_id": chat_id, "topic": key}
                seen_threads.add(saved_thread)
                seen_messages.add(saved_message)
            result = {}
            for key, (name, _description) in TOPICS.items():
                setting_key = f"leaders_forum:{chat_id}:{key}"
                row = await session.scalar(select(AppSetting).where(AppSetting.key == setting_key))
                data = _topic_data(row)
                created_topic_now = row is None
                # A stored row may represent a topic created just before a
                # Telegram timeout. Never create a replacement automatically,
                # even if its JSON or thread ID is damaged.
                if row is not None:
                    thread_id = data.get("thread_id")
                    if (
                        data.get("mode") not in (None, "forum")
                        or data.get("thread_state") not in (None, "ready")
                        or type(thread_id) is not int
                        or thread_id <= 0
                    ):
                        return {"status": "topic_needs_review", "chat_id": chat_id, "topic": key}
                else:
                    row = AppSetting(key=setting_key, value=json.dumps({"thread_state": "creating"}))
                    session.add(row)
                    await session.commit()
                    topic = await bot.create_forum_topic(chat_id, name=name)
                    thread_id = getattr(topic, "message_thread_id", None)
                    if type(thread_id) is not int or thread_id <= 0:
                        # Keep the durable creating marker: the Telegram call
                        # may have created a real topic despite a bad response.
                        return {"status": "topic_needs_review", "chat_id": chat_id, "topic": key}
                    data = {"thread_id": thread_id}
                    row.value = json.dumps(data)
                    await session.commit()
                text, keyboard = await panel(session, chat_id, key, me.username)
                snapshot = {"text": text, "keyboard": keyboard.model_dump(mode="json") if keyboard else None}
                # A damaged saved panel ID or ambiguous delivery state must
                # never trigger a fresh send, edit, or pin. Telegram may already
                # contain the panel, so require an administrator to reconcile it.
                message_id = data.get('message_id')
                message_state = data.get('message_state')
                # A legacy row may already have a published panel even when
                # its message ID/state was never saved. Only a topic created
                # during this invocation can safely send its first panel.
                if not created_topic_now and message_id is None and message_state is None:
                    return {'status':'panel_needs_review','chat_id':chat_id,'topic':key}
                if (
                    (message_id is not None and (type(message_id) is not int or message_id <= 0))
                    or (message_state == 'sent' and message_id is None)
                    or message_state not in (None, 'sent')
                ):
                    return {'status':'panel_needs_review','chat_id':chat_id,'topic':key}
                if not data.get("message_id"):
                    data['message_state']='sending'
                    row.value=json.dumps(data)
                    await session.commit()
                    message = await bot.send_message(chat_id, text=text, message_thread_id=data["thread_id"], reply_markup=keyboard)
                    message_id = getattr(message, 'message_id', None)
                    if type(message_id) is not int or message_id <= 0:
                        # The send may have succeeded; never retry blindly.
                        return {'status': 'panel_needs_review', 'chat_id': chat_id, 'topic': key}
                    data["message_id"] = message_id
                    data["message_state"] = "sent"
                    data["panel"] = snapshot
                    row.value = json.dumps(data)
                    await session.commit()
                elif data.get("panel") != snapshot:
                    try:
                        await bot.edit_message_text(chat_id=chat_id,message_id=data["message_id"],text=text,reply_markup=keyboard)
                    except Exception as exc:
                        if "message is not modified" not in str(exc).lower():
                            raise
                    data["panel"] = snapshot
                    row.value = json.dumps(data)
                    await session.commit()
                if not data.get("pinned") and getattr(member, "can_pin_messages", False):
                    if await _try_pin_panel(bot, chat_id, data["message_id"]):
                        data["pinned"] = True
                        row.value = json.dumps(data)
                        await session.commit()
                result[key] = data
            return {"status": "ready", "chat_id": chat_id, "topics": result}
        except Exception as exc:  # noqa: BLE001
            logger.warning("Leaders forum setup: %s", type(exc).__name__)
            return {"status": "error", "error": str(exc)[:500]}
