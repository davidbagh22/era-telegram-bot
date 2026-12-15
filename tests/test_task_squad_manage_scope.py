from __future__ import annotations

from types import SimpleNamespace

from app.api.v1.tasks import _can_manage_squad
from app.utils.constants import Role


def _user(uid: int, role: str) -> SimpleNamespace:
    return SimpleNamespace(id=uid, role=role)


SQUAD = SimpleNamespace(responsible_user_id=10)
TASK = SimpleNamespace(creator_id=20)


def test_other_leader_cannot_manage_foreign_squad() -> None:
    assert not _can_manage_squad(_user(30, Role.LEADER), SQUAD, TASK)
    assert not _can_manage_squad(_user(30, Role.HEAD), SQUAD, TASK)


def test_responsible_creator_and_admin_can_manage() -> None:
    assert _can_manage_squad(_user(10, Role.PARTICIPANT), SQUAD, TASK)
    assert _can_manage_squad(_user(20, Role.LEADER), SQUAD, TASK)
    assert _can_manage_squad(_user(99, Role.ADMIN), SQUAD, None)


def test_creator_without_privileged_role_cannot_manage() -> None:
    assert not _can_manage_squad(_user(20, Role.PARTICIPANT), SQUAD, TASK)
