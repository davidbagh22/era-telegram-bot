from types import SimpleNamespace

from app.handlers.leader.events_block6 import is_leader
from app.utils.constants import ApplicationStatus, Role


def _user(*, role=Role.PARTICIPANT, grants=(), **flags):
    permission_grants = [
        SimpleNamespace(
            permission=permission,
            is_active=True,
            scope_type=scope_type,
            scope_id=scope_id,
        )
        for permission, scope_type, scope_id in grants
    ]
    return SimpleNamespace(
        role=role,
        application_status=flags.get("application_status", ApplicationStatus.APPROVED),
        is_blocked=flags.get("is_blocked", False),
        is_archived=flags.get("is_archived", False),
        permission_grants=permission_grants,
    )


def test_department_events_manage_does_not_open_leader_composer() -> None:
    user = _user(grants=(("events.manage", "department", 7),))
    assert is_leader(user) is False


def test_global_events_manage_opens_leader_composer() -> None:
    user = _user(grants=(("events.manage", "global", 0),))
    assert is_leader(user) is True


def test_privileged_role_opens_leader_composer() -> None:
    assert is_leader(_user(role=Role.LEADER)) is True


def test_pending_or_blocked_leader_is_denied() -> None:
    assert (
        is_leader(
            _user(role=Role.LEADER, application_status=ApplicationStatus.PENDING)
        )
        is False
    )
    assert is_leader(_user(role=Role.LEADER, is_blocked=True)) is False
    assert is_leader(_user(role=Role.LEADER, is_archived=True)) is False
