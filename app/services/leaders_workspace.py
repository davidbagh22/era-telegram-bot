"""Shared Leaders workflows. Task remains the single source of truth."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, update, text as sql_text
from sqlalchemy.exc import IntegrityError
from app.database.models import Task, TaskDelivery, TaskParticipant, TaskSubmission, User, LeadershipAttentionItem
from app.services.audit_service import audit
from app.services.weekly_pulse_cycle_service import upsert_leader_membership
from app.utils.constants import Role, TaskStatus
from app.services import leaders_access_service as access

TERMINAL = {TaskStatus.COMPLETED, TaskStatus.CANCELLED}


async def can_create_any(session, user, settings):
    return bool(await access.scopes(session, user, settings))


async def can_manage_task(session, task, user, settings):
    return await access.permitted_scope(session, user, settings,
        department_id=task.department_id, direction_id=task.direction_id)



def meta(task):
    return (task.reward_json or {}).get('leaders', {})


def set_meta(task, **values):
    task.reward_json = {**(task.reward_json or {}), 'leaders': {**meta(task), **values}}


async def roster(session, chat_id):
    return await access.team(session, chat_id, limit=None)


async def verify_member(session, bot, settings, user):
    if not access.active(user) or not settings.leaders_chat_id:
        return False
    if user.role == Role.LEADER or await access.executive(session, user, settings) or await access.scopes(session, user, settings):
        return True
    member = await bot.get_chat_member(settings.leaders_chat_id, user.telegram_id)
    row = await upsert_leader_membership(session, leader_chat_id=settings.leaders_chat_id,
        telegram_user_id=user.telegram_id, membership_status=member.status,
        is_member=getattr(member, 'is_member', None), username=user.username,
        display_name=f'{user.first_name} {user.last_name or ""}'.strip())
    return row.is_weekly_pulse_eligible


async def task_by_id(session, task_id, chat_id, *, lock=False):
    q = select(Task).join(TaskDelivery, TaskDelivery.task_id == Task.id).where(
        Task.id == task_id, TaskDelivery.chat_key == 'leaders', TaskDelivery.chat_id == chat_id)
    if lock:
        q = q.with_for_update(of=Task).execution_options(populate_existing=True)
    return await session.scalar(q)


def compute_deadline_reminder(
    deadline: datetime | None,
    *,
    created_at: datetime | None = None,
    now: datetime | None = None,
) -> tuple[datetime | None, str | None]:
    """Compute next pre-deadline reminder instant and human label.

    - Duration >= 24h: remind 24h before deadline.
    - Duration < 24h: remind 2h before deadline (if still in the future).
    - Otherwise: None (exact deadline is shown at confirmation).
    """
    if deadline is None:
        return None, None
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    due = deadline if deadline.tzinfo is not None else deadline.replace(tzinfo=timezone.utc)
    if due <= current:
        return None, None
    origin = created_at or current
    if origin.tzinfo is None:
        origin = origin.replace(tzinfo=timezone.utc)
    total_span = due - origin
    if total_span >= timedelta(hours=24):
        candidate = due - timedelta(hours=24)
        if candidate > current:
            return candidate, "24h"
    candidate_2h = due - timedelta(hours=2)
    if candidate_2h > current:
        return candidate_2h, "2h"
    return None, None


def reminder_plan_summary(task: Task, assignee: User | None, *, now: datetime | None = None) -> dict | None:
    """Describe who, when, and where the next reminder is scheduled for admin cards."""
    if task.status in TERMINAL:
        return None
    current = now or datetime.now(timezone.utc)
    if task.status == TaskStatus.REVIEW:
        submitted_raw = meta(task).get("submitted_at")
        if isinstance(submitted_raw, str):
            try:
                submitted = datetime.fromisoformat(submitted_raw)
                if submitted.tzinfo is None:
                    submitted = submitted.replace(tzinfo=timezone.utc)
                return {
                    "kind": "review_sla",
                    "recipient_role": "reviewer",
                    "recipient_id": task.creator_id,
                    "scheduled_at": (submitted + timedelta(hours=24)).isoformat(),
                    "channel": "dm_or_leaders_chat",
                }
            except ValueError:
                pass
        return None
    if task.deadline is None:
        return None
    due = task.deadline if task.deadline.tzinfo is not None else task.deadline.replace(tzinfo=timezone.utc)
    if due <= current:
        return {
            "kind": "overdue",
            "recipient_role": "admin",
            "recipient_id": task.creator_id,
            "scheduled_at": due.isoformat(),
            "channel": "admin_queue",
        }
    remind_at, stage_kind = compute_deadline_reminder(due, created_at=getattr(task, "created_at", None), now=current)
    if remind_at is None:
        return None
    if assignee is not None:
        return {
            "kind": f"deadline_{stage_kind}",
            "recipient_role": "responsible",
            "recipient_id": assignee.id,
            "recipient_name": f"{assignee.first_name} {assignee.last_name or ''}".strip(),
            "scheduled_at": remind_at.isoformat(),
            "channel": "dm_or_leaders_chat",
        }
    return {
        "kind": "unassigned_nudge",
        "recipient_role": "author",
        "recipient_id": task.creator_id,
        "scheduled_at": remind_at.isoformat(),
        "channel": "dm_or_leaders_chat",
    }


async def recalculate_reminders(session, task: Task, *, now: datetime | None = None) -> None:
    """Keep task & leaders delivery reminder timestamps synced with current state."""
    if task.status in TERMINAL or task.status == TaskStatus.REVIEW:
        task.remind_at = None
    else:
        remind_at, _ = compute_deadline_reminder(task.deadline, created_at=getattr(task, "created_at", None), now=now)
        task.remind_at = remind_at
    task.reminder_count = 0
    for delivery in (await session.scalars(select(TaskDelivery).where(TaskDelivery.task_id == task.id))).all():
        delivery.remind_at = task.remind_at
        delivery.reminder_count = 0


async def task_team(session, task_id: int) -> list[tuple[TaskParticipant, User]]:
    if not hasattr(session, "execute"):
        return []
    rows = (
        await session.execute(
            select(TaskParticipant, User)
            .join(User, User.id == TaskParticipant.user_id)
            .where(TaskParticipant.task_id == task_id)
            .order_by(TaskParticipant.created_at.asc(), TaskParticipant.id.asc())
        )
    ).all()
    return [(part, user) for part, user in rows]


async def create_task(session, settings, creator, *, title, description='', assignee_id=None,
                      deadline=None, priority='normal', project_id=None, source='telegram', request_key=None,
                      department_id=None, direction_id=None, points=10,
                      invitee_ids: list[int] | None = None,
                      proposed_responsible_id: int | None = None,
                      event_id: int | None = None,
                      file_id: str | None = None):
    if not await access.permitted_scope(session, creator, settings, department_id=department_id, direction_id=direction_id):
        raise ValueError('Создавать задачи могут только руководители.')
    if not settings.leaders_chat_id or settings.leaders_chat_id == settings.general_chat_id:
        raise ValueError('Рабочий чат ЛИДЕРЫ не привязан.')
    if not title.strip():
        raise ValueError('Укажите задачу.')
    roster_ids = {u.id for u in await roster(session, settings.leaders_chat_id)}
    if assignee_id is not None and assignee_id not in roster_ids:
        raise ValueError('Исполнитель должен состоять в ЛИДЕРАХ и подключить бота.')
    if assignee_id is not None:
        assignee = await session.get(User, assignee_id)
        if not assignee or not await access.user_in_scope(session, assignee, department_id, direction_id):
            raise ValueError('Исполнитель не входит в выбранную команду.')
    clean_invitees: list[int] = []
    for uid in invitee_ids or []:
        if uid not in roster_ids:
            raise ValueError('Приглашённый лидер должен состоять в ЛИДЕРАХ и подключить бота.')
        member = await session.get(User, uid)
        if not member or not await access.user_in_scope(session, member, department_id, direction_id):
            raise ValueError('Приглашённый лидер не входит в выбранную команду.')
        if uid not in clean_invitees:
            clean_invitees.append(uid)
    if proposed_responsible_id is not None:
        if proposed_responsible_id not in roster_ids:
            raise ValueError('Предложенный ответственный должен состоять в ЛИДЕРАХ и подключить бота.')
        prop = await session.get(User, proposed_responsible_id)
        if not prop or not await access.user_in_scope(session, prop, department_id, direction_id):
            raise ValueError('Предложенный ответственный не входит в выбранную команду.')
        if proposed_responsible_id not in clean_invitees:
            clean_invitees.append(proposed_responsible_id)
    if not 0 <= points <= 1000:
        raise ValueError('Баллы должны быть от 0 до 1000.')
    request_hash=None
    if request_key:
        import hashlib, json
        normalized_deadline=(deadline.replace(tzinfo=timezone.utc) if deadline and deadline.tzinfo is None else deadline)
        request_hash=hashlib.sha256(json.dumps([title.strip()[:255],description.strip()[:5000] or title.strip(),assignee_id,
            department_id,direction_id,project_id,priority,points,
            normalized_deadline.astimezone(timezone.utc).isoformat() if normalized_deadline else None,
            clean_invitees, proposed_responsible_id, event_id],ensure_ascii=False).encode()).hexdigest()
        key = f'{creator.id}:{request_key}'
        if session.bind.dialect.name == 'postgresql':
            lock = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], 'big', signed=True)
            await session.execute(sql_text('SELECT pg_advisory_xact_lock(:key)'), {'key': lock})
        old = await session.scalar(select(Task).where(Task.creator_id == creator.id,
            Task.reward_json['leaders']['request_key'].as_string() == request_key))
        if old:
            saved_hash = meta(old).get('request_hash')
            if saved_hash and saved_hash != request_hash:
                raise ValueError('Подтверждение уже использовано для другой задачи.')
            if not saved_hash and (old.title, old.assignee_id, old.department_id, old.direction_id) != (title.strip()[:255], assignee_id, department_id, direction_id):
                raise ValueError('Подтверждение уже использовано для другой задачи.')
            return old
    if deadline:
        if deadline.tzinfo is None:
            raise ValueError('Для срока требуется часовой пояс.')
        if deadline <= datetime.now(timezone.utc):
            raise ValueError('Срок должен быть в будущем.')
    remind_at, _ = compute_deadline_reminder(deadline)
    task = Task(title=title.strip()[:255], description=description.strip()[:5000] or title.strip(),
        assignee_id=assignee_id, creator_id=creator.id, deadline=deadline, points=points, department_id=department_id, direction_id=direction_id,
        task_type='private', project_id=project_id, file_id=file_id,
        remind_at=remind_at)
    set_meta(
        task,
        priority=priority,
        created_via=source,
        request_key=request_key,
        request_hash=request_hash,
        accepted=False if assignee_id else None,
        proposed_responsible_id=proposed_responsible_id,
        responsible_confirmed=False if (proposed_responsible_id or assignee_id) else None,
        event_id=event_id,
        materials=[],
    )
    session.add(task)
    await session.flush()
    for uid in clean_invitees:
        session.add(TaskParticipant(task_id=task.id, user_id=uid, status='invited'))
    if assignee_id is not None and assignee_id not in clean_invitees:
        session.add(TaskParticipant(task_id=task.id, user_id=assignee_id, status='invited'))
    from app.services.leaders_topics_service import topic_id
    session.add(TaskDelivery(task_id=task.id, chat_key='leaders', chat_id=settings.leaders_chat_id,
        message_thread_id=await topic_id(session, settings.leaders_chat_id, 'tasks'),
        status='pending', remind_at=task.remind_at))
    await audit(session, actor_id=creator.id, action='leaders.task_created', entity_type='task',
                entity_id=task.id, new_value={'created_via':source,'assignee_id':assignee_id,
                'invitee_ids':clean_invitees,'proposed_responsible_id':proposed_responsible_id,'event_id':event_id})
    return task


async def join_task_team(session, task: Task, user: User) -> tuple[TaskParticipant, bool]:
    """Multi-leader «Беру»: concurrent clicks save every eligible leader.

    First «Беру» on an open task joins the team without appointing the
    responsible owner; an invited proposed-responsible leader confirms both
    membership and responsibility. Repeat clicks are idempotent.
    """
    if task.status in TERMINAL:
        raise ValueError('Задача уже закрыта.')
    if not access.active(user) or not await access.user_in_scope(session, user, task.department_id, task.direction_id):
        raise ValueError('Эта задача доступна другой команде.')
    existing = await session.scalar(
        select(TaskParticipant).where(TaskParticipant.task_id == task.id, TaskParticipant.user_id == user.id)
    )
    if existing is not None:
        if existing.status == 'joined':
            return existing, True
        existing.status = 'joined'
        participant = existing
    else:
        try:
            async with session.begin_nested():
                participant = TaskParticipant(task_id=task.id, user_id=user.id, status='joined')
                session.add(participant)
                await session.flush()
        except IntegrityError:
            participant = await session.scalar(
                select(TaskParticipant).where(TaskParticipant.task_id == task.id, TaskParticipant.user_id == user.id)
            )
            if participant is None:
                raise
            if participant.status == 'joined':
                return participant, True
            participant.status = 'joined'
    if meta(task).get('proposed_responsible_id') == user.id and task.assignee_id in {None, user.id}:
        task.assignee_id = user.id
        set_meta(task, responsible_confirmed=True, accepted=True)
    if task.status in {TaskStatus.NEW, TaskStatus.PUBLISHED}:
        task.status = TaskStatus.IN_PROGRESS
    await session.flush()
    await audit(
        session, actor_id=user.id, action='leaders.task_joined', entity_type='task', entity_id=task.id,
        new_value={'user_id': user.id, 'responsible_confirmed': task.assignee_id == user.id},
    )
    return participant, False


async def respond_to_invite(session, settings, task: Task, user: User, *, accept: bool) -> dict:
    """Explicit «Принимаю» / «Не смогу» for an invited leader."""
    if task.status in TERMINAL:
        raise ValueError('Задача уже закрыта.')
    if not access.active(user):
        raise ValueError('Доступ отозван.')
    participant = await session.scalar(
        select(TaskParticipant).where(TaskParticipant.task_id == task.id, TaskParticipant.user_id == user.id)
    )
    is_direct_assignee = task.assignee_id == user.id and not meta(task).get('accepted')
    if participant is None and not is_direct_assignee:
        raise ValueError('У вас нет приглашения в эту задачу.')
    if accept:
        if participant is None:
            participant = TaskParticipant(task_id=task.id, user_id=user.id, status='joined')
            session.add(participant)
        else:
            participant.status = 'joined'
        if meta(task).get('proposed_responsible_id') == user.id or task.assignee_id == user.id:
            task.assignee_id = user.id
            set_meta(task, accepted=True, responsible_confirmed=True)
        if task.status in {TaskStatus.NEW, TaskStatus.PUBLISHED}:
            task.status = TaskStatus.IN_PROGRESS
        await audit(session, actor_id=user.id, action='leaders.task_invite_accepted', entity_type='task', entity_id=task.id)
        return {'status': 'joined', 'responsible': task.assignee_id == user.id}

    if participant is not None:
        participant.status = 'declined'
    need_reassign = False
    if meta(task).get('proposed_responsible_id') == user.id:
        set_meta(task, proposed_responsible_id=None, responsible_confirmed=False)
        need_reassign = True
    if task.assignee_id == user.id:
        task.assignee_id = None
        set_meta(task, accepted=None, responsible_confirmed=False)
        need_reassign = True
    await _ensure_task_attention(
        session, task, owner_id=user.id, kind='leaders_task_responsible',
        text=f"Лидер отказался от задачи «{task.title}» — выберите другого лидера или ответственного.",
    )
    await recalculate_reminders(session, task)
    await audit(
        session, actor_id=user.id, action='leaders.task_invite_declined', entity_type='task', entity_id=task.id,
        new_value={'need_reassign': need_reassign},
    )
    return {'status': 'declined', 'need_reassign': need_reassign}


async def leave_task_team(session, settings, task: Task, user: User) -> dict:
    """Leader leaves the team; preserves materials/history and flags missing responsible."""
    if task.status in TERMINAL:
        raise ValueError('Задача уже закрыта.')
    participant = await session.scalar(
        select(TaskParticipant).where(TaskParticipant.task_id == task.id, TaskParticipant.user_id == user.id)
    )
    was_responsible = task.assignee_id == user.id
    if participant is None and not was_responsible:
        raise ValueError('Вы не участвуете в этой задаче.')
    if participant is not None:
        participant.status = 'left'
    if was_responsible:
        task.assignee_id = None
        set_meta(task, accepted=None, responsible_confirmed=False, proposed_responsible_id=None)
        await _ensure_task_attention(
            session, task, owner_id=user.id, kind='leaders_task_responsible',
            text=f"Назначить ответственного по задаче «{task.title}»: прежний ответственный вышел из команды.",
        )
        await recalculate_reminders(session, task)
    await audit(
        session, actor_id=user.id, action='leaders.task_left', entity_type='task', entity_id=task.id,
        new_value={'was_responsible': was_responsible},
    )
    return {'left': True, 'was_responsible': was_responsible}


async def set_responsible(session, settings, task: Task, actor: User, responsible_id: int | None) -> None:
    """Admin appoints one responsible leader while preserving team, materials and history."""
    if not await can_manage_task(session, task, actor, settings):
        raise ValueError('Назначать ответственного может руководство.')
    if task.status in TERMINAL:
        raise ValueError('Задача уже закрыта.')
    if task.status == TaskStatus.REVIEW:
        raise ValueError('Сначала примите или верните текущий результат.')
    old_resp = task.assignee_id
    if responsible_id is not None:
        if responsible_id not in {u.id for u in await roster(session, settings.leaders_chat_id)}:
            raise ValueError('Ответственный должен состоять в ЛИДЕРАХ.')
        target = await session.get(User, responsible_id)
        if not target or not await access.user_in_scope(session, target, task.department_id, task.direction_id):
            raise ValueError('Ответственный не входит в выбранную команду.')
        part = await session.scalar(
            select(TaskParticipant).where(TaskParticipant.task_id == task.id, TaskParticipant.user_id == responsible_id)
        )
        if part is None:
            session.add(TaskParticipant(task_id=task.id, user_id=responsible_id, status='joined'))
            confirmed = False
        else:
            confirmed = part.status == 'joined'
            if part.status in {'declined', 'left'}:
                part.status = 'invited'
        task.assignee_id = responsible_id
        set_meta(task, proposed_responsible_id=responsible_id, responsible_confirmed=confirmed, accepted=confirmed)
        await _resolve_task_attention(session, task.id, kind='leaders_task_responsible')
    else:
        task.assignee_id = None
        set_meta(task, proposed_responsible_id=None, responsible_confirmed=False, accepted=None)
    await recalculate_reminders(session, task)
    await audit(
        session, actor_id=actor.id, action='leaders.task_responsible_changed', entity_type='task', entity_id=task.id,
        old_value={'assignee_id': old_resp}, new_value={'assignee_id': responsible_id},
    )


async def add_task_material(
    session, settings, task: Task, user: User, *, text: str = '', link: str = '', file_id: str | None = None
) -> dict:
    """Any joined team member or responsible leader can attach materials."""
    if not access.active(user):
        raise ValueError('Доступ отозван.')
    if task.status in TERMINAL:
        raise ValueError('Задача уже закрыта.')
    if not await _is_team_member_or_manager(session, settings, task, user):
        raise ValueError('Добавлять материалы могут участники команды задачи.')
    clean_text = (text or '').strip()[:3000]
    clean_link = (link or '').strip()[:500]
    if clean_link and not clean_link.startswith(('https://', 'http://')):
        raise ValueError('Ссылка должна начинаться с https:// или http://.')
    if not clean_text and not clean_link and not file_id:
        raise ValueError('Добавьте текст, ссылку или файл.')
    entry = {
        'id': f"m-{int(datetime.now(timezone.utc).timestamp() * 1000)}-{user.id}",
        'user_id': user.id,
        'user_name': f"{user.first_name} {user.last_name or ''}".strip(),
        'text': clean_text,
        'link': clean_link or None,
        'file_id': file_id,
        'created_at': datetime.now(timezone.utc).isoformat(),
    }
    materials = list(meta(task).get('materials') or [])
    materials.append(entry)
    set_meta(task, materials=materials[-50:])
    await audit(session, actor_id=user.id, action='leaders.task_material_added', entity_type='task', entity_id=task.id,
                new_value={'has_file': bool(file_id), 'has_link': bool(clean_link)})
    return entry


async def _is_team_member_or_manager(session, settings, task: Task, user: User) -> bool:
    if task.assignee_id == user.id:
        return True
    part = await session.scalar(
        select(TaskParticipant).where(
            TaskParticipant.task_id == task.id,
            TaskParticipant.user_id == user.id,
            TaskParticipant.status == 'joined',
        )
    )
    if part is not None:
        return True
    return await can_manage_task(session, task, user, settings)


async def _ensure_task_attention(session, task: Task, *, owner_id: int, kind: str, text: str) -> LeadershipAttentionItem:
    item = await session.scalar(select(LeadershipAttentionItem).where(
        LeadershipAttentionItem.type == kind,
        LeadershipAttentionItem.scope_type == 'task',
        LeadershipAttentionItem.scope_id == task.id,
        LeadershipAttentionItem.status.in_(['open', 'in_progress']),
    ))
    if item is None:
        item = LeadershipAttentionItem(
            type=kind, scope_type='task', scope_id=task.id,
            owner_id=owner_id, responsible_id=task.creator_id, severity='high', status='open',
        )
        session.add(item)
    item.resolution = text[:2000]
    await session.flush()
    return item


async def _resolve_task_attention(session, task_id: int, *, kind: str) -> None:
    items = (await session.scalars(select(LeadershipAttentionItem).where(
        LeadershipAttentionItem.type == kind,
        LeadershipAttentionItem.scope_type == 'task',
        LeadershipAttentionItem.scope_id == task_id,
        LeadershipAttentionItem.status.in_(['open', 'in_progress']),
    ))).all()
    now = datetime.now(timezone.utc)
    for item in items:
        item.status = 'resolved'
        item.resolved_at = now


async def check_responsible_access(session, settings, task: Task) -> bool:
    """Detect if responsible leader lost access and raise «Назначить ответственного»."""
    if task.status in TERMINAL or task.assignee_id is None:
        return True
    user = await session.get(User, task.assignee_id)
    if user is None or not access.active(user) or not await access.user_in_scope(session, user, task.department_id, task.direction_id):
        old_id = task.assignee_id
        task.assignee_id = None
        set_meta(task, accepted=None, responsible_confirmed=False, proposed_responsible_id=None)
        await _ensure_task_attention(
            session, task, owner_id=old_id, kind='leaders_task_responsible',
            text=f"Назначить ответственного по задаче «{task.title}»: прежний ответственный потерял доступ.",
        )
        await recalculate_reminders(session, task)
        return False
    return True


async def claim_task(session, task, user):
    if not access.active(user) or not await access.user_in_scope(session, user, task.department_id, task.direction_id):
        raise ValueError('Эта задача доступна другой команде.')
    result = await session.execute(update(Task).where(Task.id == task.id,
        Task.assignee_id.is_(None), Task.status.in_([TaskStatus.NEW, TaskStatus.PUBLISHED]))
        .values(assignee_id=user.id).execution_options(synchronize_session=False))
    if result.rowcount != 1:
        raise ValueError('Задачу уже взял другой участник.')
    await session.refresh(task)
    set_meta(task, accepted=True)
    await audit(session, actor_id=user.id, action='leaders.task_claimed', entity_type='task', entity_id=task.id)


async def change_task(session, settings, task, user, action, value=None):
    if not access.active(user):
        raise ValueError('Доступ отозван.')
    if task.status in TERMINAL:
        raise ValueError('Задача уже закрыта.')
    if action in {'start', 'submit', 'decline'}:
        if task.assignee_id != user.id:
            raise ValueError('Действие доступно ответственному исполнителю.')
    elif action in {'block', 'question'}:
        if not await _is_team_member_or_manager(session, settings, task, user):
            raise ValueError('Запросить помощь может участник команды задачи.')
    elif not await can_manage_task(session, task, user, settings):
        raise ValueError('Действие доступно автору и руководству.')
    old = {'status':str(task.status), 'assignee_id':task.assignee_id,
           'deadline':(task.deadline.isoformat() if task.deadline else "") if task.deadline else None}
    if action == 'decline':
        if task.status not in {TaskStatus.NEW, TaskStatus.PUBLISHED} or meta(task).get('accepted'):
            raise ValueError('Начатую задачу можно передать через руководителя.')
        part = await session.scalar(
            select(TaskParticipant).where(TaskParticipant.task_id == task.id, TaskParticipant.user_id == user.id)
        )
        if part is not None:
            part.status = 'declined'
        task.assignee_id = None
        set_meta(task, accepted=None, responsible_confirmed=False, proposed_responsible_id=None)
        await _ensure_task_attention(
            session, task, owner_id=user.id, kind='leaders_task_responsible',
            text=f"Лидер отказался от задачи «{task.title}» — выберите другого ответственного.",
        )
        await recalculate_reminders(session, task)
    elif action == 'start':
        if task.status not in {TaskStatus.NEW, TaskStatus.PUBLISHED, TaskStatus.OVERDUE}:
            raise ValueError('Задача уже начата.')
        task.status = TaskStatus.IN_PROGRESS
        set_meta(task, accepted=True, responsible_confirmed=True)
    elif action == 'assign':
        await set_responsible(session, settings, task, user, value)
        return
    elif action == 'deadline':
        if value is not None and (value.tzinfo is None or value <= datetime.now(timezone.utc)):
            raise ValueError('Укажите будущий срок с часовым поясом.')
        if task.status == TaskStatus.OVERDUE and value is not None:
            pending = await session.scalar(select(TaskSubmission.id).where(TaskSubmission.task_id == task.id, TaskSubmission.status == 'pending').limit(1))
            task.status = TaskStatus.REVIEW if pending else TaskStatus.IN_PROGRESS
            await _resolve_task_attention(session, task.id, kind='overdue_tasks')
        task.deadline = value
        await recalculate_reminders(session, task)
    elif action == 'urgent':
        set_meta(task, priority='urgent' if value else 'normal')
    elif action == 'cancel':
        task.status = TaskStatus.CANCELLED
        await recalculate_reminders(session, task)
        await _resolve_task_attention(session, task.id, kind='leaders_task')
        await _resolve_task_attention(session, task.id, kind='leaders_task_responsible')
        await _resolve_task_attention(session, task.id, kind='overdue_tasks')
    elif action in {'block','question'}:
        task.comment = str(value).strip()[:2000]
        set_meta(task, blocked=action == 'block')
        await _ensure_task_attention(session, task, owner_id=user.id, kind='leaders_task', text=task.comment)
    elif action == 'submit':
        if task.status == TaskStatus.REVIEW:
            raise ValueError('Результат уже ожидает проверки.')
        text, file_id = value if isinstance(value, tuple) else (str(value or ''), None)
        materials = list(meta(task).get('materials') or [])
        if not text and not file_id:
            if not materials:
                raise ValueError('Добавьте текст, ссылку, файл или фото.')
            text = 'Итог сдан с прикреплёнными материалами команды.'
        joined_ids = list((await session.scalars(
            select(TaskParticipant.user_id).where(
                TaskParticipant.task_id == task.id, TaskParticipant.status == 'joined'
            )
        )).all())
        collaborators = [uid for uid in joined_ids if uid != user.id]
        session.add(TaskSubmission(
            task_id=task.id, user_id=user.id, text=text, file_id=file_id,
            collaborators_json=collaborators, status='pending',
        ))
        task.status = TaskStatus.REVIEW
        submitted_at = datetime.now(timezone.utc).isoformat()
        set_meta(task, blocked=False, submitted_at=submitted_at)
        await recalculate_reminders(session, task)
    elif action in {'accept','return'}:
        if task.assignee_id == user.id:
            raise ValueError('Результат должен проверить другой руководитель.')
        if action == 'return' and not str(value or '').strip():
            raise ValueError('Укажите, что требуется исправить.')
        submission = await session.scalar(select(TaskSubmission).where(TaskSubmission.task_id == task.id,
            TaskSubmission.status == 'pending').order_by(TaskSubmission.id.desc()).with_for_update())
        if submission is None or task.status != TaskStatus.REVIEW:
            raise ValueError('Нет результата на проверке.')
        from app.services.task_review_service import decide_submission
        assignee = await session.get(User, submission.user_id)
        await decide_submission(session, submission, task, assignee,
            action='approve' if action == 'accept' else 'revision', comment=value or '', actor=user, settings=settings)
        if action == 'accept':
            task.status = TaskStatus.COMPLETED
            set_meta(task, completed_at=datetime.now(timezone.utc).isoformat(), blocked=False)
            await _resolve_task_attention(session, task.id, kind='leaders_task')
            await _resolve_task_attention(session, task.id, kind='leaders_task_responsible')
            await _resolve_task_attention(session, task.id, kind='overdue_tasks')
        else:
            task.status = TaskStatus.IN_PROGRESS
            set_meta(task, last_return_comment=str(value).strip()[:2000], submitted_at=None)
        await recalculate_reminders(session, task)
    else:
        raise ValueError('Неизвестное действие.')
    await audit(session, actor_id=user.id, action=f'leaders.task_{action}', entity_type='task',
                entity_id=task.id, old_value=old, new_value={'status':str(task.status), 'assignee_id':task.assignee_id,
                    'deadline':task.deadline.isoformat() if task.deadline else None})


def deadline_label(value, fmt='%d.%m.%Y %H:%M'):
    from zoneinfo import ZoneInfo
    return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).astimezone(ZoneInfo('Asia/Yerevan')).strftime(fmt) if value else 'Без срока'
