import re
import sys
import types
from pathlib import Path

from app import observability

ROOT = Path(__file__).resolve().parents[1]


def test_sentry_is_noop_without_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert observability.init_sentry(release="abc") is False


def test_sentry_init_without_pii(monkeypatch):
    calls = {}
    fake = types.ModuleType("sentry_sdk")
    fake.init = lambda **kwargs: calls.update(kwargs)
    monkeypatch.setitem(sys.modules, "sentry_sdk", fake)
    monkeypatch.setenv("SENTRY_DSN", "https://key@example.invalid/1")

    assert observability.init_sentry(release="abc123") is True
    assert calls["send_default_pii"] is False
    assert calls["release"] == "abc123"
    assert calls["traces_sample_rate"] == 0

    event = {"request": {"headers": {"Authorization": "x", "X-Telegram-Init-Data": "y", "Accept": "a"}, "cookies": {"s": "1"}, "data": "body"}}
    scrubbed = calls["before_send"](event, {})
    assert scrubbed["request"]["headers"] == {"Authorization": "[Filtered]", "X-Telegram-Init-Data": "[Filtered]", "Accept": "a"}
    assert "cookies" not in scrubbed["request"] and "data" not in scrubbed["request"]


def test_sentry_init_with_locked_real_sdk(monkeypatch):
    sentry_sdk = __import__("sentry_sdk")
    monkeypatch.setenv("SENTRY_DSN", "https://key@example.invalid/1")
    try:
        assert observability.init_sentry(release="abc123") is True
        options = sentry_sdk.get_client().options
        assert options["send_default_pii"] is False
        assert options["release"] == "abc123"
    finally:
        sentry_sdk.get_client().close(timeout=0)
        sentry_sdk.init(dsn=None)


def _names(text: str) -> set[str]:
    names = set()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = re.match(r"[A-Za-z0-9_.\-]+", line)
        if match:
            names.add(match.group(0).lower().replace("_", "-"))
    return names


def test_every_requirement_is_pinned_in_lock():
    lock = (ROOT / "requirements-lock.txt").read_text()
    pinned = {line.split("==")[0].lower().replace("_", "-") for line in lock.splitlines() if "==" in line and not line.startswith("#")}
    missing = _names((ROOT / "requirements.txt").read_text()) - pinned
    assert not missing, f"Run scripts/update_requirements_lock.sh; unpinned: {sorted(missing)}"
