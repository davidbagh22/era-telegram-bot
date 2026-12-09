from __future__ import annotations

from dataclasses import dataclass
from typing import TypeGuard

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import User
from app.utils.constants import Role


@dataclass(frozen=True)
class AuthorizationDecision:
    allowed: bool
    reason: str = ""


def active_permissions(user: User | None) -> set[str]:
    return {
        grant.permission
        for grant in (getattr(user, "permission_grants", None) or [])
        if grant.is_active
    }


def active_global_permissions(user: User | None) -> set[str]:
    """Unscoped operations require a global grant, never any department grant.

    active_permissions remains a capability inventory for UI. A handler with
    no object/scope check must use this narrower authorization view instead.
    Missing/malformed scope metadata fails closed.
    """
    return {
        grant.permission
        for grant in (getattr(user, 'permission_grants', None) or [])
        if grant.is_active and getattr(grant, 'scope_type', None) == 'global'
        and getattr(grant, 'scope_id', None) == 0
    }


def has_active_telegram_identity(user: User | None, telegram_id: int) -> TypeGuard[User]:
    """Require the active database identity of the current Telegram sender."""
    return (
        user is not None
        and not user.is_blocked
        and not user.is_archived
        and getattr(user, "telegram_id", None) == telegram_id
    )


def is_full_admin(user: User | None, settings: Settings, telegram_id: int) -> bool:
    """Configured admin IDs require an active matching persisted identity."""
    if not has_active_telegram_identity(user, telegram_id):
        return False
    return telegram_id in settings.admin_ids or user.role == Role.ADMIN


def can_view_people(user: User | None, settings: Settings, telegram_id: int) -> bool:
    if is_full_admin(user, settings, telegram_id):
        return True
    if not has_active_telegram_identity(user, telegram_id):
        return False
    return bool(active_global_permissions(user).intersection({"people.view", "people.manage"}))


def can_manage_people(user: User | None, settings: Settings, telegram_id: int) -> bool:
    if is_full_admin(user, settings, telegram_id):
        return True
    if not has_active_telegram_identity(user, telegram_id):
        return False
    return "people.manage" in active_global_permissions(user)


def can_manage_permissions(
    user: User | None, settings: Settings, telegram_id: int
) -> bool:
    return is_full_admin(user, settings, telegram_id)


def can_manage_events(user: User | None, settings: Settings, telegram_id: int) -> bool:
    if is_full_admin(user, settings, telegram_id):
        return True
    if not has_active_telegram_identity(user, telegram_id):
        return False
    return "events.manage" in active_global_permissions(user)


def can_manage_tasks(user: User | None, settings: Settings, telegram_id: int) -> bool:
    if is_full_admin(user, settings, telegram_id):
        return True
    if not has_active_telegram_identity(user, telegram_id):
        return False
    return "tasks.manage" in active_global_permissions(user)


def can_manage_partners(user: User | None, settings: Settings, telegram_id: int) -> bool:
    if is_full_admin(user, settings, telegram_id):
        return True
    if not has_active_telegram_identity(user, telegram_id):
        return False
    return "partners.manage" in active_global_permissions(user)


async def active_full_admin_count(session: AsyncSession, settings: Settings) -> int:
    admin_conditions = [User.role == Role.ADMIN]
    if settings.admin_ids:
        admin_conditions.append(User.telegram_id.in_(settings.admin_ids))
    return int(
        await session.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.is_blocked.is_(False),
                User.is_archived.is_(False),
                or_(*admin_conditions),
            )
        )
        or 0
    )


async def can_change_role(
    session: AsyncSession,
    *,
    actor: User | None,
    actor_telegram_id: int,
    target: User,
    new_role: Role,
    settings: Settings,
) -> AuthorizationDecision:
    # docs/AUTHORIZATION_MATRIX.md: role changes are full-admin only.
    # people.manage must not elevate (or demote) anyone into/out of
    # PRIVILEGED_ROLES / admin via API or bot callbacks.
    if not can_manage_permissions(actor, settings, actor_telegram_id):
        return AuthorizationDecision(
            False, "Менять роли может только действующий администратор"
        )
    if actor and actor.id == target.id and target.role != new_role.value:
        return AuthorizationDecision(False, "Нельзя менять собственную роль")
    if target.telegram_id in settings.admin_ids and new_role != Role.ADMIN:
        return AuthorizationDecision(
            False, "Основного администратора нельзя понизить из бота"
        )
    if target.role == Role.ADMIN and new_role != Role.ADMIN:
        if await active_full_admin_count(session, settings) <= 1:
            return AuthorizationDecision(
                False, "Нельзя понизить последнего администратора"
            )
    return AuthorizationDecision(True)


async def can_change_permission(
    *,
    actor: User | None,
    target: User,
) -> AuthorizationDecision:
    if actor and actor.id == target.id:
        return AuthorizationDecision(False, "Нельзя менять собственные права")
    return AuthorizationDecision(True)


async def can_change_access_status(
    session: AsyncSession,
    *,
    actor: User | None,
    target: User,
    settings: Settings,
) -> AuthorizationDecision:
    # docs/AUTHORIZATION_MATRIX.md: block/archive are full-admin only.
    # people.manage must not disable accounts (lateral escalation / lockout).
    actor_telegram_id = getattr(actor, "telegram_id", None)
    if actor_telegram_id is None or not can_manage_permissions(
        actor, settings, int(actor_telegram_id)
    ):
        return AuthorizationDecision(
            False, "Менять доступ может только действующий администратор"
        )
    if actor and actor.id == target.id:
        return AuthorizationDecision(False, "Нельзя изменить собственный доступ")
    if target.telegram_id in settings.admin_ids:
        return AuthorizationDecision(
            False, "Основного администратора нельзя заблокировать или архивировать из бота"
        )
    if target.role == Role.ADMIN and await active_full_admin_count(session, settings) <= 1:
        return AuthorizationDecision(
            False, "Нельзя отключить последнего администратора"
        )
    return AuthorizationDecision(True)
