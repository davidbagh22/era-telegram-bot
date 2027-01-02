"""Every admin section named by a bot button exists in the Mini App."""
import re
from pathlib import Path

from app.handlers.admin.legacy_action_bridge import LEGACY_ADMIN_ACTIONS
from app.keyboards.participant import open_page_button

ROOT = Path(__file__).resolve().parents[1]
ADMIN = ROOT / "frontend/src/screens"


def known_sections() -> set[str]:
    return (set(re.findall(r'\{ key: "([a-z-]+)"', (ADMIN / "admin/AdminAllToolsScreen.tsx").read_text()))
            | set(re.findall(r'section === "([a-z-]+)"', (ADMIN / "AdminScreen.tsx").read_text())))


def test_sections_used_by_the_bot_exist():
    used = {name for path in (ROOT / "app").rglob("*.py")
            for name in re.findall(r'admin\?([a-z-]+)"', path.read_text())}
    assert {"broadcast", "tasks-review", "attendance-proofs", "offers"} <= used
    assert used | {name for name in LEGACY_ADMIN_ACTIONS.values() if name} <= known_sections()


def test_exact_page_address():
    def url(path):
        return open_page_button("https://era.test/app/", path, "Открыть").inline_keyboard[0][0].web_app.url
    assert url("admin?offers") == "https://era.test/app/?eraPath=admin&adminSection=offers"
    assert url("admin/events/3") == "https://era.test/app/?eraPath=admin%2Fevents%2F3"
    assert open_page_button("", "pulse", "Открыть") is None
