from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Direction, Task, TaskParticipant, User, UserDirection
from app.utils.constants import TaskStatus

ARCHIVE_STATUSES = {"completed", "cancelled", "rejected"}
ACTIVE_MEMBERSHIP_STATUSES = {"pending", "accepted", "joined"}
ACCEPTED_MEMBERSHIP_STATUSES = {"accepted", "joined"}
_EXPIRABLE_STATUSES = {TaskStatus.NEW, TaskStatus.PUBLISHED, TaskStatus.IN_PROGRESS}


def _utc_deadline(deadline: datetime | None) -> datetime | None:
    if deadline is None:
        return None
    if deadline.tzinfo is None:
        return deadline.replace(tzinfo=timezone.utc)
    return deadline.astimezone(timezone.utc)


def is_task_expired(task: Task, *, now: datetime | None = None) -> bool:
    deadline = _utc_deadline(getattr(task, "deadline", None))
    if deadline is None:
        return False
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return deadline < current


def effective_task_status(
    task: Task, *, completed: bool = False, now: datetime | None = None
) -> str:
    if completed:
        return TaskStatus.COMPLETED.value
    status = str(getattr(task, "status", "") or "")
    if status in ARCHIVE_STATUSES or status == TaskStatus.OVERDUE:
        return status
    if status in _EXPIRABLE_STATUSES and is_task_expired(task, now=now):
        return TaskStatus.OVERDUE.value
    return status


def matches_task_audience(task: Task, user: User) -> bool:
    role = (task.audience_filter_json or {}).get("role")
    return not role or role == user.role


async def get_membership(
    session: AsyncSession, task_id: int, user_id: int
) -> TaskParticipant | None:
    return await session.scalar(
        select(TaskParticipant).where(
            TaskParticipant.task_id == task_id, TaskParticipant.user_id == user_id
        )
    )


async def media_team_access(session: AsyncSession, user: User) -> bool:
    """Read current DB membership, never a cached profile or Telegram-group presence."""
    member = select(UserDirection.id).join(Direction, Direction.id == UserDirection.direction_id).where(
        UserDirection.user_id == user.id, UserDirection.status == "approved", Direction.name == "Медиа").exists()
    leader = select(Direction.id).where(Direction.name == "Медиа", Direction.leader_id == user.id).exists()
    return await session.scalar(select(User.id).where(User.id == user.id, User.is_blocked.is_(False),
        User.is_archived.is_(False), User.application_status == "approved", or_(member, leader))) is not None


async def can_view(session: AsyncSession, task: Task, user: User, settings=None) -> bool:
    if _is_media_task(task):
        if settings is not None:
            from app.services.media_service import can_manage_media
            if await can_manage_media(session, user, settings):
                return True
        if not await media_team_access(session, user):
            return False
    if task.assignee_id == user.id:
        return True
    membership = await get_membership(session, task.id, user.id)
    if membership and membership.status in ACTIVE_MEMBERSHIP_STATUSES:
        return True
    return (
        task.task_type == "challenge"
        and task.status == "published"
        and matches_task_audience(task, user)
    )


async def can_submit(session: AsyncSession, task: Task, user: User) -> bool:
    if _is_media_task(task) and not await media_team_access(session, user):
        return False
    if task.assignee_id == user.id:
        return True
    membership = await get_membership(session, task.id, user.id)
    return bool(membership and membership.status in ACCEPTED_MEMBERSHIP_STATUSES)


def is_joined_or_assigned(task: Task, joined_ids: set[int], user: User) -> bool:
    return task.assignee_id == user.id or task.id in joined_ids


def is_open_public_task(
    task: Task,
    joined_ids: set[int],
    user: User,
    *,
    now: datetime | None = None,
) -> bool:
    return (
        task.task_type == "challenge"
        and task.status == "published"
        and not is_task_expired(task, now=now)
        and not is_joined_or_assigned(task, joined_ids, user)
        and matches_task_audience(task, user)
    )


async def list_for_user(session: AsyncSession, user: User) -> list[Task]:
    direct_tasks = (
        await session.scalars(
            select(Task).where(
                or_(
                    Task.assignee_id == user.id,
                    ((Task.task_type == "challenge") & (Task.status == "published")),
                )
            )
        )
    ).all()
    memberships = (
        await session.scalars(
            select(TaskParticipant).where(TaskParticipant.user_id == user.id)
        )
    ).all()
    tasks_by_id = {task.id: task for task in direct_tasks}
    joined_ids = {
        membership.task_id
        for membership in memberships
        if membership.status in ACTIVE_MEMBERSHIP_STATUSES
    }
    for membership in memberships:
        if membership.task_id in joined_ids:
            task = await session.get(Task, membership.task_id)
            if task:
                tasks_by_id[task.id] = task
    tasks = sorted(tasks_by_id.values(), key=lambda item: (item.deadline is None, item.deadline.isoformat() if item.deadline else '', item.id))
    media_allowed = await media_team_access(session, user) if any(_is_media_task(task) for task in tasks) else False
    return [
        task
        for task in tasks
        if (not _is_media_task(task) or media_allowed) and (task.assignee_id == user.id
        or task.id in joined_ids
        or matches_task_audience(task, user))
    ]


async def joined_task_ids(
    session: AsyncSession, user: User, tasks: list[Task]
) -> set[int]:
    if not tasks:
        return {task.id for task in tasks if task.assignee_id == user.id}
    participants = (
        await session.scalars(
            select(TaskParticipant).where(
                TaskParticipant.user_id == user.id,
                TaskParticipant.task_id.in_([task.id for task in tasks]),
            )
        )
    ).all()
    joined = {
        item.task_id for item in participants if item.status in ACTIVE_MEMBERSHIP_STATUSES
    }
    joined.update(task.id for task in tasks if task.assignee_id == user.id)
    return joined


async def completed_task_ids(
    session: AsyncSession, user: User, tasks: list[Task]
) -> set[int]:
    public_ids = [
        task.id for task in tasks if (_reward(task).get("public_task"))
    ]
    if not public_ids:
        return set()
    completed = (
        await session.scalars(
            select(TaskParticipant.task_id).where(
                TaskParticipant.user_id == user.id,
                TaskParticipant.task_id.in_(public_ids),
                TaskParticipant.status == "completed",
            )
        )
    ).all()
    return set(completed)


def _reward(task: Task) -> dict:
    return getattr(task, "reward_json", None) or {}


def _is_community_mission(task: Task) -> bool:
    return bool((_reward(task).get("community_mission") or {}).get("code"))


def _is_media_task(task: Task) -> bool:
    return bool(_reward(task).get("media_task"))


def _is_self_service_task(task: Task) -> bool:
    # Only explicitly tagged system task types bypass the legacy application
    # review. All pre-existing public challenge tasks keep the old pending flow.
    return _is_community_mission(task) or _is_media_task(task) or bool(_reward(task).get('public_task'))


async def _sync_mission_squad(
    session: AsyncSession, task: Task, user: User
) -> None:
    if not _is_community_mission(task):
        return
    # Lazy import avoids turning TaskService <-> CommunityMissionService into
    # a module import cycle. Both Bot and Mini App use this one claim path, so
    # Task Squad formation cannot drift between interfaces.
    from app.services.community_mission_service import sync_task_squad_after_claim

    await sync_task_squad_after_claim(
        session, task, participant_user_id=user.id
    )


async def claim(
    session: AsyncSession, task: Task | None, user: User
) -> tuple[TaskParticipant | None, str | None]:
    """Join a published challenge task.

    Community Missions and Media Hub tasks are explicitly self-serve. Other
    existing challenge tasks preserve the legacy pending-review behavior.

    Existing membership is resolved before capacity so repeated opens/claims
    remain idempotent even for SOLO/max=1 work.
    """
    app_status = getattr(user, "application_status", None)
    if (
        getattr(user, "is_blocked", False)
        or getattr(user, "is_archived", False)
        or (app_status is not None and app_status != "approved")
    ):
        return None, "closed"
    if task is not None:
        task = await session.scalar(select(Task).where(Task.id == task.id).with_for_update().execution_options(populate_existing=True))
    if (
        task is None
        or task.task_type != "challenge"
        or task.status != "published"
        or is_task_expired(task)
        or not matches_task_audience(task, user)
    ):
        return None, "closed"

    if _is_media_task(task) and not await media_team_access(session, user):
        return None, "closed"

    current = (
        await session.scalars(
            select(TaskParticipant).where(TaskParticipant.task_id == task.id)
        )
    ).all()
    self_service = _is_self_service_task(task)
    existing = next((item for item in current if item.user_id == user.id), None)

    if existing:
        if existing.status == "completed":
            return existing, "completed"
        if existing.status == "rejected":
            accepted = [
                item
                for item in current
                if item.status in ACCEPTED_MEMBERSHIP_STATUSES
                and item.user_id != user.id
            ]
            if task.max_participants and len(accepted) >= task.max_participants:
                return None, "full"
            existing.status = "joined" if self_service else "pending"
            await session.flush()
            await _sync_mission_squad(session, task, user)
            return existing, None
        if self_service and existing.status == "pending":
            occupied = sum(item.status in ACCEPTED_MEMBERSHIP_STATUSES and item.user_id != user.id for item in current)
            if task.max_participants and occupied >= task.max_participants:
                return None, "full"
            existing.status = "joined"
            await session.flush()
            await _sync_mission_squad(session, task, user)
            return existing, None
        if existing.status == "pending":
            return existing, "already_pending"
        return existing, "already_joined"

    accepted = [item for item in current if item.status in ACCEPTED_MEMBERSHIP_STATUSES]
    if task.max_participants and len(accepted) >= task.max_participants:
        return None, "full"

    participant = TaskParticipant(
        task_id=task.id,
        user_id=user.id,
        status="joined" if self_service else "pending",
    )
    session.add(participant)
    await session.flush()
    await _sync_mission_squad(session, task, user)
    return participant, None
