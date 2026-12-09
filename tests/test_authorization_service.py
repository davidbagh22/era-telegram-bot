from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from app.config import Settings
from app.services.authorization_service import (
    active_permissions,
    can_change_access_status,
    can_change_permission,
    can_change_role,
    can_manage_events,
    can_manage_partners,
    can_manage_people,
    can_manage_tasks,
    can_view_people,
)
from app.utils.constants import Role


def _user(
    *,
    user_id: int = 1,
    telegram_id: int = 100,
    role: Role | str = Role.PARTICIPANT,
    blocked: bool = False,
    archived: bool = False,
    permissions: tuple[str, ...] = (),
):
    return SimpleNamespace(
        id=user_id,
        telegram_id=telegram_id,
        role=role.value if isinstance(role, Role) else role,
        is_blocked=blocked,
        is_archived=archived,
        permission_grants=[
            SimpleNamespace(permission=permission, is_active=True, scope_type='global', scope_id=0)
            for permission in permissions
        ],
    )


class AuthorizationServiceAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_user_cannot_change_own_role_even_by_direct_callback(self) -> None:
        session = SimpleNamespace(scalar=AsyncMock(return_value=2))
        settings = Settings(bot_token="1234567890:test", admin_ids=[])
        actor = _user(user_id=1, role=Role.ADMIN)

        decision = await can_change_role(
            session,
            actor=actor,
            actor_telegram_id=actor.telegram_id,
            target=actor,
            new_role=Role.PARTICIPANT,
            settings=settings,
        )

        self.assertFalse(decision.allowed)
        self.assertIn("собственную роль", decision.reason)

    async def test_last_admin_cannot_be_demoted_blocked_or_archived(self) -> None:
        session = SimpleNamespace(scalar=AsyncMock(return_value=1))
        settings = Settings(bot_token="1234567890:test", admin_ids=[])
        actor = _user(user_id=1, role=Role.ADMIN)
        target = _user(user_id=2, telegram_id=200, role=Role.ADMIN)

        role_decision = await can_change_role(
            session,
            actor=actor,
            actor_telegram_id=actor.telegram_id,
            target=target,
            new_role=Role.LEADER,
            settings=settings,
        )
        access_decision = await can_change_access_status(
            session, actor=actor, target=target, settings=settings
        )

        self.assertFalse(role_decision.allowed)
        self.assertIn("последнего администратора", role_decision.reason)
        self.assertFalse(access_decision.allowed)
        self.assertIn("последнего администратора", access_decision.reason)

    async def test_primary_settings_admin_cannot_be_demoted_or_disabled(self) -> None:
        session = SimpleNamespace(scalar=AsyncMock(return_value=2))
        settings = Settings(bot_token="1234567890:test", admin_ids=[200])
        actor = _user(user_id=1, role=Role.ADMIN)
        target = _user(user_id=2, telegram_id=200, role=Role.ADMIN)

        role_decision = await can_change_role(
            session,
            actor=actor,
            actor_telegram_id=actor.telegram_id,
            target=target,
            new_role=Role.LEADER,
            settings=settings,
        )
        access_decision = await can_change_access_status(
            session, actor=actor, target=target, settings=settings
        )

        self.assertFalse(role_decision.allowed)
        self.assertIn("Основного администратора", role_decision.reason)
        self.assertFalse(access_decision.allowed)
        self.assertIn("Основного администратора", access_decision.reason)

    async def test_user_cannot_toggle_own_permissions(self) -> None:
        user = _user(user_id=1, role=Role.ADMIN)

        decision = await can_change_permission(actor=user, target=user)

        self.assertFalse(decision.allowed)
        self.assertIn("собственные права", decision.reason)


def test_delegated_people_permissions_do_not_grant_full_admin() -> None:
    settings = Settings(bot_token="1234567890:test", admin_ids=[])
    viewer = _user(permissions=("people.view",))
    manager = _user(permissions=("people.manage",))

    assert can_view_people(viewer, settings, viewer.telegram_id)
    assert not can_manage_people(viewer, settings, viewer.telegram_id)
    assert can_manage_people(manager, settings, manager.telegram_id)


class RoleChangeAuthorizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_people_manage_cannot_elevate_to_privileged_role(self) -> None:
        session = SimpleNamespace(scalar=AsyncMock(return_value=2))
        settings = Settings(bot_token="1234567890:test", admin_ids=[])
        actor = _user(user_id=1, permissions=("people.manage",))
        target = _user(user_id=2, telegram_id=200, role=Role.PARTICIPANT)

        decision = await can_change_role(
            session,
            actor=actor,
            actor_telegram_id=actor.telegram_id,
            target=target,
            new_role=Role.LEADER,
            settings=settings,
        )

        self.assertFalse(decision.allowed)
        self.assertIn("администратор", decision.reason)

    async def test_people_manage_cannot_block_or_archive(self) -> None:
        session = SimpleNamespace(scalar=AsyncMock(return_value=2))
        settings = Settings(bot_token="1234567890:test", admin_ids=[])
        actor = _user(user_id=1, permissions=("people.manage",))
        target = _user(user_id=2, telegram_id=200, role=Role.PARTICIPANT)

        decision = await can_change_access_status(
            session, actor=actor, target=target, settings=settings
        )

        self.assertFalse(decision.allowed)
        self.assertIn("администратор", decision.reason)

    async def test_full_admin_can_change_non_admin_role(self) -> None:
        session = SimpleNamespace(scalar=AsyncMock(return_value=2))
        settings = Settings(bot_token="1234567890:test", admin_ids=[])
        actor = _user(user_id=1, role=Role.ADMIN)
        target = _user(user_id=2, telegram_id=200, role=Role.PARTICIPANT)

        decision = await can_change_role(
            session,
            actor=actor,
            actor_telegram_id=actor.telegram_id,
            target=target,
            new_role=Role.LEADER,
            settings=settings,
        )

        self.assertTrue(decision.allowed)


def test_blocked_user_loses_delegated_permissions_immediately() -> None:
    settings = Settings(bot_token="1234567890:test", admin_ids=[])
    blocked = _user(blocked=True, permissions=("people.manage",))

    assert active_permissions(blocked) == {"people.manage"}
    assert not can_view_people(blocked, settings, blocked.telegram_id)
    assert not can_manage_people(blocked, settings, blocked.telegram_id)


def test_can_manage_events_requires_admin_or_specific_grant() -> None:
    settings = Settings(bot_token="1234567890:test", admin_ids=[])
    admin = _user(role=Role.ADMIN)
    grantee = _user(permissions=("events.manage",))
    bystander = _user(permissions=("people.manage",))

    assert can_manage_events(admin, settings, admin.telegram_id)
    assert can_manage_events(grantee, settings, grantee.telegram_id)
    assert not can_manage_events(bystander, settings, bystander.telegram_id)


def test_can_manage_events_denied_when_blocked() -> None:
    settings = Settings(bot_token="1234567890:test", admin_ids=[])
    blocked = _user(blocked=True, permissions=("events.manage",))

    assert not can_manage_events(blocked, settings, blocked.telegram_id)


def test_can_manage_tasks_requires_admin_or_specific_grant() -> None:
    settings = Settings(bot_token="1234567890:test", admin_ids=[])
    admin = _user(role=Role.ADMIN)
    grantee = _user(permissions=("tasks.manage",))
    bystander = _user(permissions=("events.manage",))

    assert can_manage_tasks(admin, settings, admin.telegram_id)
    assert can_manage_tasks(grantee, settings, grantee.telegram_id)
    assert not can_manage_tasks(bystander, settings, bystander.telegram_id)


def test_can_manage_partners_requires_admin_or_specific_grant() -> None:
    settings = Settings(bot_token="1234567890:test", admin_ids=[])
    admin = _user(role=Role.ADMIN)
    grantee = _user(permissions=("partners.manage",))
    bystander = _user(permissions=("tasks.manage",))

    assert can_manage_partners(admin, settings, admin.telegram_id)
    assert can_manage_partners(grantee, settings, grantee.telegram_id)
    assert not can_manage_partners(bystander, settings, bystander.telegram_id)


def test_blocked_or_archived_user_in_admin_ids_is_not_full_admin():
    from types import SimpleNamespace
    from app.services.authorization_service import is_full_admin
    settings = SimpleNamespace(admin_ids=[7])
    ok = SimpleNamespace(telegram_id=7, role=Role.ADMIN, is_blocked=False, is_archived=False)
    assert is_full_admin(ok, settings, 7)
    assert not is_full_admin(None, settings, 7)
    # A caller must not borrow a different persisted user's admin role.
    assert not is_full_admin(ok, settings, 8)
    assert not is_full_admin(SimpleNamespace(role=Role.ADMIN, is_blocked=False, is_archived=False), settings, 7)
    for flag in ("is_blocked", "is_archived"):
        bad = SimpleNamespace(telegram_id=7, role=Role.ADMIN, is_blocked=False, is_archived=False)
        setattr(bad, flag, True)
        assert not is_full_admin(bad, settings, 7)
        assert not is_full_admin(bad, SimpleNamespace(admin_ids=[]), 8)



def test_legacy_admin_router_denies_blocked_or_archived_settings_admin() -> None:
    from app.middlewares.admin_bot_access import has_admin_bot_access

    settings = Settings(bot_token="1234567890:test", admin_ids=[7])
    active = _user(telegram_id=7, role=Role.ADMIN)
    assert has_admin_bot_access(active, settings, 7)
    assert not has_admin_bot_access(None, settings, 7)

    for blocked, archived in ((True, False), (False, True)):
        disabled = _user(telegram_id=7, role=Role.ADMIN, blocked=blocked, archived=archived)
        assert not has_admin_bot_access(disabled, settings, 7)
        assert not has_admin_bot_access(disabled, Settings(bot_token="1234567890:test", admin_ids=[]), 7)

    participant = _user(telegram_id=8, role=Role.PARTICIPANT)
    assert not has_admin_bot_access(participant, settings, 8)
