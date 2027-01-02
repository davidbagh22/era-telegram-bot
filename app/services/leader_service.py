from __future__ import annotations
from app.services.leaders_workspace import deadline_label

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import (
    AppSetting,
    Event,
    Project,
    Task,
    TaskDelivery,
    TaskParticipant,
    User,
    UserDepartment,
    UserDirection,
)
from app.keyboards.participant import open_app_button
from app.services.audit_service import audit
from app.services.notification_service import safe_send
from app.utils.constants import ApplicationStatus, Role, TaskStatus
from app.utils.deep_links import miniapp_task_url, telegram_miniapp_start_url

OPEN_TASK_TYPE = "challenge"
TASK_POINT_PRESETS = (40, 80, 150, 200)
LEGACY_TASK_POINTS_DEFAULT = 10

# The 4 org chats a task announcement can be dispatched to (2026-08 master
# spec section 31) -- same 4 keys as chat_access_service.CHAT_SETTING_KEYS,
# duplicated here as a plain tuple rather than importing that dict to avoid
# a service->service import for 4 literal strings.
CHAT_DESTINATION_KEYS = ("general", "internal", "external", "leaders")


def normalize_task_points(points: int) -> int:
    """Enforce the approved task economy at the service boundary.

    10 is kept only as a compatibility alias for older callers that relied
    on the historical API default. It is normalized to the standard 80-point
    preset, so no newly-created task can persist an arbitrary reward value.
    """
    if points == LEGACY_TASK_POINTS_DEFAULT:
        return 80
    if points not in TASK_POINT_PRESETS:
        raise ValueError("invalid_points_preset")
    return points


def _destination_chat_id(settings: Settings, chat_key: str) -> int | None:
    return {
        "general": settings.general_chat_id,
        "internal": settings.internal_department_chat_id,
        "external": settings.external_department_chat_id,
        "leaders": settings.leaders_chat_id,
    }.get(chat_key)


async def _resolve_destination_thread_id(
    session: AsyncSession,
    chat_id: int,
    chat_key: str,
) -> tuple[int | None, str | None]:
    if chat_key != "leaders":
        return None, None
    row = await session.scalar(
        select(AppSetting).where(AppSetting.key == f"leaders_forum:{chat_id}:tasks")
    )
    if row is None:
        return None, None
    from app.services.leaders_topics_service import delivery_topic

    try:
        thread_id = await delivery_topic(session, chat_id, "tasks")
    except ValueError as exc:
        return None, str(exc)[:500]
    return thread_id, None


def group_task_button(settings: Settings, task_id: int) -> InlineKeyboardMarkup | None:
    """Telegram allows web app buttons only in private chats; a group gets the ordinary Mini App link."""
    url = telegram_miniapp_start_url(getattr(settings, "bot_username", "") or "", f"task_{task_id}")
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Открыть задание", url=url)]]) if url else None


def reminder_time(deadline: datetime | None, now: datetime) -> datetime | None:
    """A day before the deadline; for a short task three hours before; for a very short one nothing."""
    if deadline is None:
        return None
    due = deadline if deadline.tzinfo else deadline.replace(tzinfo=timezone.utc)
    return next((due - gap for gap in (timedelta(days=1), timedelta(hours=3)) if due - gap > now), None)


async def _in_leaders_digest(session: AsyncSession, settings: Settings | None, person: User,
                             deadline: datetime | None) -> bool:
    """Seat holders of 2027 already get a day-before notice, see goals_2027_reminders."""
    if settings is None or deadline is None or not getattr(settings, "goals_2027_reminders_enabled", False):
        return False
    from app.services.feature_flags import Feature, feature_enabled
    from app.services.goals_2027 import roster
    from app.services.goals_2027_plan import END, START, YEREVAN
    due = deadline if deadline.tzinfo else deadline.replace(tzinfo=timezone.utc)
    if (not START <= due.astimezone(YEREVAN).date() <= END
            or not feature_enabled(settings, Feature.GOALS_2027, person.telegram_id)):
        return False
    return person.id in await roster(session, settings, datetime.now(YEREVAN).date())


async def tell_application(session: AsyncSession, bot: Bot | None, task: Task, applicant: User) -> None:
    """The author of an open task learns about a new helper and decides right in the chat."""
    author = await session.get(User, task.creator_id)
    if bot is None or author is None or author.id == applicant.id or author.is_blocked or author.is_archived:
        return
    await safe_send(
        bot, author.telegram_id,
        f"Новая заявка на задание\n\n{task.title}\n"
        f"Участник: {applicant.first_name} {applicant.last_name or ''}".strip(),
        InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Принять", callback_data=f"leader:taskapp:accept:{task.id}:{applicant.id}"),
            InlineKeyboardButton(text="Отклонить", callback_data=f"leader:taskapp:reject:{task.id}:{applicant.id}"),
        ]]))


async def dispatch_task_to_chats(
    session: AsyncSession,
    bot: Bot | None,
    settings: Settings,
    task: Task,
    destinations: list[str],
    *,
    miniapp_url: str = "",
) -> list[TaskDelivery]:
    """Announces a task in each requested chat and records one TaskDelivery
    row per destination, success or failure -- never raises, since task
    creation itself must succeed regardless of whether Telegram delivery
    does (2026-08 master spec section 32: "создано, но не доставлено", not
    a rolled-back task). Unbound/unknown chat keys are recorded as an
    immediate failure (no chat_id to send to) rather than silently skipped,
    so they show up in the same "not delivered" list an admin/leader
    reviews, with a real reason instead of nothing."""
    deliveries: list[TaskDelivery] = []
    keyboard = group_task_button(settings, task.id) if miniapp_url else None
    text = f"📌 Новое задание ЭРА\n\n{task.title}\n{task.description}\n\nБаллы: {task.points}"
    for chat_key in destinations:
        chat_id = _destination_chat_id(settings, chat_key)
        if chat_id is None:
            delivery = TaskDelivery(task_id=task.id, chat_key=chat_key, chat_id=0, status="failed", error="chat_not_bound")
            session.add(delivery)
            deliveries.append(delivery)
            continue
        thread_id, route_error = await _resolve_destination_thread_id(session, chat_id, chat_key)
        if route_error is not None:
            delivery = TaskDelivery(
                task_id=task.id,
                chat_key=chat_key,
                chat_id=chat_id,
                status="failed",
                error=route_error,
            )
            session.add(delivery)
            deliveries.append(delivery)
            continue
        delivery = await _send_and_record(
            session, bot, chat_id, chat_key, task.id, text, keyboard, message_thread_id=thread_id
        )
        deliveries.append(delivery)
    await session.flush()
    return deliveries


async def _send_and_record(
    session: AsyncSession,
    bot: Bot | None,
    chat_id: int,
    chat_key: str,
    task_id: int,
    text: str,
    keyboard: InlineKeyboardMarkup | None,
    *,
    message_thread_id: int | None = None,
) -> TaskDelivery:
    if bot is None:
        delivery = TaskDelivery(
            task_id=task_id,
            chat_key=chat_key,
            chat_id=chat_id,
            message_thread_id=message_thread_id,
            status="failed",
            error="bot_unavailable",
        )
        session.add(delivery)
        return delivery
    try:
        send_kwargs: dict[str, object] = {"reply_markup": keyboard}
        if message_thread_id is not None:
            send_kwargs["message_thread_id"] = message_thread_id
        message = await bot.send_message(chat_id, text, **send_kwargs)
        delivery = TaskDelivery(
            task_id=task_id,
            chat_key=chat_key,
            chat_id=chat_id,
            message_thread_id=message_thread_id,
            telegram_message_id=message.message_id,
            status="sent",
            sent_at=datetime.now().astimezone(),
        )
    except TelegramAPIError as exc:
        delivery = TaskDelivery(
            task_id=task_id,
            chat_key=chat_key,
            chat_id=chat_id,
            message_thread_id=message_thread_id,
            status="failed",
            error=str(exc)[:500],
        )
    session.add(delivery)
    return delivery


async def retry_task_delivery(
    session: AsyncSession,
    bot: Bot | None,
    delivery: TaskDelivery,
    task: Task,
    *,
    keyboard: InlineKeyboardMarkup | None = None,
    settings: Settings | None = None,
) -> TaskDelivery:
    """Re-attempts exactly one failed destination -- not the whole task,
    since the other destinations may already have succeeded and resending
    to them would just duplicate the announcement."""
    if delivery.chat_key.startswith("dept:"):
        # These use the durable department queue, never the legacy retry path.
        return delivery
    chat_id = _destination_chat_id(settings, delivery.chat_key) if settings is not None else delivery.chat_id
    if not chat_id:
        updated = TaskDelivery(
            task_id=task.id,
            chat_key=delivery.chat_key,
            chat_id=0,
            status="failed",
            error="chat_not_bound",
        )
        session.add(updated)
        await session.flush()
        return updated
    thread_id, route_error = await _resolve_destination_thread_id(session, chat_id, delivery.chat_key)
    if route_error is not None:
        updated = TaskDelivery(
            task_id=task.id,
            chat_key=delivery.chat_key,
            chat_id=chat_id,
            status="failed",
            error=route_error,
        )
        session.add(updated)
        await session.flush()
        return updated
    text = f"📌 Новое задание ЭРА\n\n{task.title}\n{task.description}\n\nБаллы: {task.points}"
    updated = await _send_and_record(
        session, bot, chat_id, delivery.chat_key, task.id, text, keyboard, message_thread_id=thread_id
    )
    await session.flush()
    return updated


def scope_ids(user: User) -> tuple[set[int], set[int]]:
    return (
        {item.department_id for item in user.departments},
        {item.direction_id for item in user.directions},
    )


async def list_scope_participants(session: AsyncSession, user: User) -> list[User]:
    if user.role == Role.ADMIN:
        query = select(User).where(User.application_status == ApplicationStatus.APPROVED)
    else:
        department_ids, direction_ids = scope_ids(user)
        query = (
            select(User)
            .outerjoin(UserDepartment)
            .outerjoin(UserDirection)
            .where(
                User.application_status == ApplicationStatus.APPROVED,
                or_(
                    UserDepartment.department_id.in_(department_ids or {-1}),
                    UserDirection.direction_id.in_(direction_ids or {-1}),
                ),
            )
        )
    rows = await session.scalars(query.order_by(User.first_name))
    return list(rows.unique().all())


async def list_scope_events(session: AsyncSession, user: User) -> list[Event]:
    query = select(Event)
    if user.role != Role.ADMIN:
        department_ids, direction_ids = scope_ids(user)
        query = query.where(
            or_(
                Event.department_id.in_(department_ids or {-1}),
                Event.direction_id.in_(direction_ids or {-1}),
                Event.created_by == user.id,
            )
        )
    rows = await session.scalars(query.order_by(Event.event_date.desc()).limit(30))
    return list(rows.all())


async def list_scope_projects(session: AsyncSession, user: User) -> list[Project]:
    query = select(Project)
    if user.role != Role.ADMIN:
        department_ids, direction_ids = scope_ids(user)
        query = query.where(
            or_(
                Project.department_id.in_(department_ids or {-1}),
                Project.direction_id.in_(direction_ids or {-1}),
            )
        )
    rows = await session.scalars(query.order_by(Project.created_at.desc()).limit(30))
    return list(rows.all())


async def list_created_tasks(session: AsyncSession, user: User) -> list[Task]:
    rows = await session.scalars(
        select(Task).where(Task.creator_id == user.id).order_by(Task.deadline).limit(30)
    )
    return list(rows.all())


async def zone_today_counts(session: AsyncSession, user: User) -> dict[str, int]:
    """Aggregate zone pulse counts — not limited by overview preview lists."""
    from app.services.event_service import event_local_today

    now = datetime.now(timezone.utc)
    today = event_local_today(now)
    tomorrow = today + timedelta(days=1)
    # Match task_service.effective_task_status() expiry set (NEW/PUBLISHED/IN_PROGRESS).
    expirable = (TaskStatus.NEW, TaskStatus.PUBLISHED, TaskStatus.IN_PROGRESS)

    in_review = await session.scalar(
        select(func.count())
        .select_from(Task)
        .where(Task.creator_id == user.id, Task.status == TaskStatus.REVIEW)
    )

    overdue = await session.scalar(
        select(func.count())
        .select_from(Task)
        .where(
            Task.creator_id == user.id,
            or_(
                Task.status == TaskStatus.OVERDUE,
                and_(
                    Task.status.in_(expirable),
                    Task.deadline.is_not(None),
                    Task.deadline < now,
                ),
            ),
        )
    )

    event_query = select(func.count()).select_from(Event).where(
        Event.event_date.in_([today, tomorrow])
    )
    if user.role != Role.ADMIN:
        department_ids, direction_ids = scope_ids(user)
        event_query = event_query.where(
            or_(
                Event.department_id.in_(department_ids or {-1}),
                Event.direction_id.in_(direction_ids or {-1}),
                Event.created_by == user.id,
            )
        )
    events_soon = await session.scalar(event_query)

    return {
        "tasks_in_review": int(in_review or 0),
        "tasks_overdue": int(overdue or 0),
        "events_soon": int(events_soon or 0),
    }


async def _creation_scope(session, creator, *, settings=None, assignee=None):
    from types import SimpleNamespace
    from app.services import leaders_access_service as access
    settings=settings or SimpleNamespace(admin_ids=[])
    available=await access.scopes(session,creator,settings)
    if ('global',0) in available:
        return None,None
    for kind, ident in sorted(available):
        department_id=ident if kind=='department' else None
        direction_id=ident if kind=='direction' else None
        if assignee is None or await access.user_in_scope(session,assignee,department_id,direction_id):
            return department_id,direction_id
    raise PermissionError('Нет права создавать задачи этой команде. Откройте раздел «Лидеры».')


async def create_assigned_task(
    session: AsyncSession,
    *,
    creator: User,
    assignee: User,
    title: str,
    description: str,
    deadline: datetime | None,
    points: int,
    bot: Bot | None,
    miniapp_url: str = "",
    settings: Settings | None = None,
) -> Task:
    points = normalize_task_points(points)
    department_id,direction_id=await _creation_scope(session,creator,settings=settings,assignee=assignee)
    task = Task(
        title=title,
        description=description,
        department_id=department_id,direction_id=direction_id,
        assignee_id=assignee.id,
        creator_id=creator.id,
        deadline=deadline,
        points=points,
        remind_at=None if await _in_leaders_digest(session, settings, assignee, deadline)
        else reminder_time(deadline, datetime.now(timezone.utc)),
    )
    session.add(task)
    await session.flush()
    if bot is not None:
        # task.id only exists after the flush above, so the deep link is
        # built here rather than by the caller (see app/api/v1/leader.py).
        keyboard = open_app_button(miniapp_task_url(miniapp_url, task.id)) if miniapp_url else None
        await safe_send(
            bot,
            assignee.telegram_id,
            f"У Вас новая задача ЭРА.\n\n{task.title}\n{task.description}\n\n"
            f"Дедлайн: {deadline_label(task.deadline, '%d.%m.%Y %H:%M')}",
            keyboard,
        )
    await audit(
        session, actor_id=creator.id, action="task.created", entity_type="task", entity_id=task.id
    )
    return task


async def create_open_task(
    session: AsyncSession,
    *,
    creator: User,
    title: str,
    description: str,
    deadline: datetime | None,
    points: int,
    max_participants: int,
    destinations: list[str] | None = None,
    bot: Bot | None = None,
    settings: Settings | None = None,
    miniapp_url: str = "",
    department_route: tuple[int, str] | None = None,
) -> Task:
    # destinations/bot/settings/miniapp_url are all optional and default to
    # "dispatch nothing" -- existing callers (the bot-native
    # app/handlers/leader/open_tasks.py flow, which has no chat-selection
    # UI) are unaffected; this keeps create_open_task()'s return type as
    # just Task rather than breaking every existing caller's unpacking.
    # Deliveries are read back afterwards via list_task_deliveries(),
    # not returned here.
    points = normalize_task_points(points)
    if not 1 <= max_participants <= 50:
        raise ValueError("invalid_max_participants")
    if department_route is not None:
        from app.database.goals_2027_models import DepartmentChat
        from app.services.department_chats import allowed_departments
        from app.services.goals_2027 import roster
        from app.services.goals_2027_plan import YEREVAN

        department_id, revision = department_route
        direction_id = None
        if (not settings or not settings.department_task_delivery_enabled or settings.dev_auth_enabled
                or settings.feature_goals_2027 != "ALL"
                or creator.id not in await roster(session, settings, datetime.now(YEREVAN).date())
                or department_id not in await allowed_departments(session, creator, settings)):
            raise PermissionError("Недоступный департамент.")
        route = await session.get(DepartmentChat, department_id, with_for_update=True, populate_existing=True)
        if (not route or not route.enabled or route.revision != revision
                or route.bound_by != settings.era_chair_user_id):
            raise ValueError("binding_changed")
    else:
        department_id,direction_id=await _creation_scope(session,creator,settings=settings)
    if (department_id or direction_id) and destinations:
        raise PermissionError('Объявление всей команде требует отдельного права.')
    unknown = set(destinations or []) - set(CHAT_DESTINATION_KEYS)
    if unknown:
        raise ValueError("invalid_destination")
    task = Task(
        title=title,
        department_id=department_id,direction_id=direction_id,
        description=description,
        assignee_id=None,
        creator_id=creator.id,
        deadline=deadline,
        points=points,
        remind_at=reminder_time(deadline, datetime.now(timezone.utc)),
        task_type=OPEN_TASK_TYPE,
        status="published",
        max_participants=max_participants,
    )
    session.add(task)
    await session.flush()
    await audit(
        session,
        actor_id=creator.id,
        action="task.open_published",
        entity_type="task",
        entity_id=task.id,
    )
    # Task creation itself is already committed to the session above
    # regardless of what happens next -- dispatch_task_to_chats() never
    # raises, so a Telegram outage can never roll this back (2026-08
    # master spec section 32).
    if settings is not None and getattr(settings, "department_task_delivery_enabled", False) and department_id:
        from app.services.department_chats import enqueue
        from app.services.leaders_access_service import scopes
        # Never choose a destination on behalf of a multi-scope author.
        if department_route or await scopes(session, creator, settings) == {("department", department_id)}:
            await enqueue(session, settings, task, creator)
    if destinations and settings is not None:
        await dispatch_task_to_chats(session, bot, settings, task, destinations, miniapp_url=miniapp_url)
    return task


async def list_task_deliveries(session: AsyncSession, task_id: int) -> list[TaskDelivery]:
    """Most-recent attempt per chat_key -- a retried delivery adds a new
    row (audit-trail style, consistent with AuditLog elsewhere in this
    app) rather than overwriting the failed one, so this reads the latest
    per destination rather than every row ever recorded. Ordered by id,
    not created_at -- a retry immediately after the original attempt can
    land in the same server_default=func.now() second, and id is the one
    monotonic, insertion-order-reliable tiebreaker SQLite and Postgres
    both actually guarantee."""
    rows = (
        await session.scalars(
            select(TaskDelivery).where(TaskDelivery.task_id == task_id).order_by(TaskDelivery.id.desc())
        )
    ).all()
    latest: dict[str, TaskDelivery] = {}
    for row in rows:
        latest.setdefault(row.chat_key, row)
    return list(latest.values())


@dataclass(frozen=True)
class OpenTaskApplication:
    participant: TaskParticipant
    applicant: User


@dataclass(frozen=True)
class OpenTaskWithApplications:
    task: Task
    applications: list[OpenTaskApplication]
    deliveries: list[TaskDelivery] = field(default_factory=list)


async def list_open_tasks_with_applications(
    session: AsyncSession, user: User
) -> list[OpenTaskWithApplications]:
    tasks = await session.scalars(
        select(Task)
        .where(
            Task.creator_id == user.id,
            Task.task_type == OPEN_TASK_TYPE,
            Task.status != TaskStatus.CANCELLED,
        )
        .order_by(Task.deadline)
    )
    result: list[OpenTaskWithApplications] = []
    for task in tasks.all():
        participants = await session.scalars(
            select(TaskParticipant).where(TaskParticipant.task_id == task.id)
        )
        applications: list[OpenTaskApplication] = []
        for participant in participants.all():
            applicant = await session.get(User, participant.user_id)
            if applicant is None:
                continue
            applications.append(OpenTaskApplication(participant=participant, applicant=applicant))
        deliveries = await list_task_deliveries(session, task.id)
        result.append(OpenTaskWithApplications(task=task, applications=applications, deliveries=deliveries))
    return result


async def decide_task_application(
    session: AsyncSession,
    *,
    task: Task,
    target: User,
    action: str,
    actor: User,
    bot: Bot | None,
    keyboard: InlineKeyboardMarkup | None = None,
) -> TaskParticipant:
    if action not in ("accept", "reject"):
        raise ValueError("unknown_action")
    if task.creator_id != actor.id:
        raise PermissionError("not_task_owner")
    await _creation_scope(session,actor,assignee=target)
    participant = await session.scalar(
        select(TaskParticipant).where(
            TaskParticipant.task_id == task.id, TaskParticipant.user_id == target.id
        )
    )
    if participant is None:
        raise ValueError("application_not_found")
    if action == "accept":
        accepted = await session.scalars(
            select(TaskParticipant).where(
                TaskParticipant.task_id == task.id,
                TaskParticipant.status.in_(["accepted", "joined"]),
            )
        )
        if task.max_participants and len(accepted.all()) >= task.max_participants:
            raise ValueError("capacity_reached")
        participant.status = "accepted"
        if bot is not None:
            await safe_send(
                bot,
                target.telegram_id,
                "Вас приняли в открытую задачу ЭРА.\n\n"
                f"{task.title}\n\nОткройте Личный кабинет → Мои задачи и отправьте результат "
                "после выполнения.",
                keyboard,
            )
    else:
        participant.status = "rejected"
        if bot is not None:
            await safe_send(
                bot,
                target.telegram_id,
                "Заявка на открытую задачу не была принята.\n\n"
                f"{task.title}\n\nБудут новые возможности — выбирайте следующую задачу в "
                "личном кабинете.",
            )
    await audit(
        session,
        actor_id=actor.id,
        action=f"task.application_{action}",
        entity_type="task",
        entity_id=task.id,
        new_value={"user_id": target.id},
    )
    return participant
