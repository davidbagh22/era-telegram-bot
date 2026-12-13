from __future__ import annotations

import base64
import hashlib
import hmac
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.security import create_session_token, decode_session_token
from app.api.session_revocation import is_session_revoked, revoke_user_sessions
from app.api.v1.leader import AssignedTaskCreateIn, OpenTaskCreateIn
from app.webapp import security_headers_middleware

SECRET = "test-secret"


class _FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, object] = {}

    async def set(self, key, value, ex=None):
        self.data[key] = value

    async def get(self, key):
        return self.data.get(key)


class SessionRevocationTests(unittest.IsolatedAsyncioTestCase):
    async def test_new_tokens_carry_issued_at(self) -> None:
        token, _ = create_session_token(telegram_id=42, secret=SECRET, ttl_seconds=60)
        payload = decode_session_token(token, SECRET)
        self.assertIsNotNone(payload.issued_at_ms)

    async def test_legacy_two_field_token_still_decodes(self) -> None:
        raw = f"42:{int(time.time()) + 60}"
        sig = hmac.new(SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest()
        enc = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
        payload = decode_session_token(f"{enc}.{sig}", SECRET)
        self.assertEqual(payload.telegram_id, 42)
        self.assertIsNone(payload.issued_at_ms)

    async def test_revocation_invalidates_older_tokens_only(self) -> None:
        redis = _FakeRedis()
        old_token, _ = create_session_token(telegram_id=42, secret=SECRET, ttl_seconds=60)
        old = decode_session_token(old_token, SECRET).issued_at_ms
        time.sleep(0.002)
        self.assertFalse(await is_session_revoked(redis, 42, old))
        self.assertTrue(await revoke_user_sessions(redis, 42))
        self.assertTrue(await is_session_revoked(redis, 42, old))
        self.assertTrue(await is_session_revoked(redis, 42, None))
        self.assertFalse(await is_session_revoked(redis, 43, old))
        # Re-auth right after revocation (same wall-clock second) must work.
        time.sleep(0.002)
        fresh_token, _ = create_session_token(telegram_id=42, secret=SECRET, ttl_seconds=60)
        fresh = decode_session_token(fresh_token, SECRET).issued_at_ms
        self.assertFalse(await is_session_revoked(redis, 42, fresh))

    async def test_redis_errors_fail_open(self) -> None:
        broken = SimpleNamespace(get=AsyncMock(side_effect=RuntimeError("down")),
                                 set=AsyncMock(side_effect=RuntimeError("down")))
        self.assertFalse(await is_session_revoked(broken, 42, 0))
        self.assertFalse(await revoke_user_sessions(broken, 42))
        self.assertFalse(await is_session_revoked(None, 42, 0))


class LeaderTaskPayloadLimitTests(unittest.TestCase):
    def test_oversized_title_and_description_are_rejected(self) -> None:
        base = {"deadline": "2030-01-01T00:00:00Z"}
        with self.assertRaises(ValidationError):
            OpenTaskCreateIn(title="x" * 256, description="ok", **base)
        with self.assertRaises(ValidationError):
            AssignedTaskCreateIn(assignee_id=1, title="ok", description="x" * 3501, **base)
        OpenTaskCreateIn(title="x" * 255, description="x" * 3500, **base)


class HstsBehindProxyTests(unittest.TestCase):
    def _client(self) -> TestClient:
        app = FastAPI()
        app.middleware("http")(security_headers_middleware)

        @app.get("/health")
        async def health():
            return {"ok": True}

        return TestClient(app)

    def test_hsts_sent_when_proxy_reports_https(self) -> None:
        response = self._client().get("/health", headers={"X-Forwarded-Proto": "https"})
        self.assertIn("max-age=", response.headers.get("Strict-Transport-Security", ""))

    def test_no_hsts_on_plain_http(self) -> None:
        response = self._client().get("/health")
        self.assertNotIn("Strict-Transport-Security", response.headers)


if __name__ == "__main__":
    unittest.main()
