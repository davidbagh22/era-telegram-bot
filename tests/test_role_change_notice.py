from types import SimpleNamespace

from app.services.role_change_notice import ADMIN_GUIDE, role_change_messages
from app.utils.constants import Role


def _settings(supervised=()):
    return SimpleNamespace(owner_supervised_admin_telegram_ids=list(supervised))


def test_supervised_admin_gets_welcome_and_guide_with_own_name():
    target = SimpleNamespace(first_name="Анна", telegram_id=42)
    welcome, guide = role_change_messages(target, Role.ADMIN, _settings([42]))
    assert welcome.startswith("✨ Анна, здравствуйте!")
    assert "Теперь вы администратор ЭРА" in welcome
    assert guide == ADMIN_GUIDE


def test_unsupervised_admin_keeps_short_notice():
    target = SimpleNamespace(first_name="Анна", telegram_id=42)
    (text,) = role_change_messages(target, Role.ADMIN, _settings([7]))
    assert text.startswith("Ваша роль в ЭРА обновлена")


def test_supervised_admin_is_told_about_owner_notices():
    target = SimpleNamespace(first_name="", telegram_id=42)
    welcome, _ = role_change_messages(target, Role.ADMIN, _settings([42]))
    assert welcome.startswith("✨ Здравствуйте!")
    assert "уведомления о ваших действиях в админке" in welcome


def test_other_roles_keep_short_notice():
    target = SimpleNamespace(first_name="Анна", telegram_id=42)
    (text,) = role_change_messages(target, Role.LEADER, _settings())
    assert text.startswith("Ваша роль в ЭРА обновлена")
