from types import SimpleNamespace

from app.services.era_efficiency_service import _top_interest


def _user(desired_path: str | None, skills: list[str] | None = None):
    return SimpleNamespace(desired_path=desired_path, skills=skills or [])


def test_role_and_status_labels_are_not_reported_as_interests() -> None:
    users = [
        _user("Участник"),
        _user("participant"),
        _user("Лидер", ["Активный участник"]),
        _user("Волонтёрство", ["участник"]),
        _user("Волонтёрство"),
    ]
    assert _top_interest(users) == ("Волонтёрство", 2)


def test_only_role_labels_yield_no_interest() -> None:
    assert _top_interest([_user("Участник"), _user("participant", ["Лидер"])]) == (None, 0)
