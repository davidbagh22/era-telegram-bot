"""Admin manual certificate PDF render — no DB issue, no Telegram."""
from __future__ import annotations

import base64
import unittest
from io import BytesIO

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.api.deps import get_current_user, get_settings
from app.api.v1.router import api_router
from app.config import Settings
from app.database.models import User
from app.utils.constants import ApplicationStatus, Role


def _user(telegram_id: int, **overrides) -> User:
    defaults = {
        "telegram_id": telegram_id,
        "first_name": f"User{telegram_id}",
        "last_name": None,
        "phone": "+10000000000",
        "city": "City",
        "education_work": "Work",
        "occupation": "Occupation",
        "motivation": "Motivation",
        "available_time": "Evenings",
        "desired_path": "participant",
        "personal_data_consent": True,
        "is_channel_subscribed": True,
        "application_status": ApplicationStatus.APPROVED,
        "role": Role.PARTICIPANT,
    }
    defaults.update(overrides)
    user = User(**defaults)
    user.permission_grants = []
    return user


def _client(user: User) -> TestClient:
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_settings] = lambda: Settings(bot_token="1234567890:test-token")
    return TestClient(app)


class AdminManualCertificatesTests(unittest.TestCase):
    def test_admin_can_render_multiple_pdfs_without_preview_banner(self) -> None:
        admin = _user(9001, role=Role.ADMIN, first_name="Admin")
        response = _client(admin).post(
            "/api/v1/admin/certificates/render",
            json={
                "event_title": "Образовательные мастер-классы для молодёжи",
                "event_date": "2026-11-28",
                "recipients": [
                    "Багдасарян Давид Саргисович",
                    "Анна Петрова",
                    "Багдасарян Давид Саргисович",  # duplicate ignored
                ],
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertFalse(body["persisted"])
        self.assertFalse(body["delivered"])
        self.assertEqual(body["count"], 2)
        self.assertEqual(len(body["files"]), 2)

        first = body["files"][0]
        self.assertEqual(first["full_name"], "Багдасарян Давид Саргисович")
        self.assertEqual(first["document_number"], "ERA-CERT-ADMIN-001")
        pdf = base64.b64decode(first["pdf_base64"])
        self.assertTrue(pdf.startswith(b"%PDF"))
        text = " ".join((PdfReader(BytesIO(pdf)).pages[0].extract_text() or "").split())
        self.assertIn("Багдасарян Давид Саргисович", text)
        self.assertIn("Образовательные мастер-классы для молодёжи", text)
        self.assertIn("28 ноября 2026 года", text)
        self.assertIn("ERA-CERT-ADMIN-001", text)
        self.assertNotIn("ПРЕДПРОСМОТР", text)
        self.assertNotIn("ещё не выдан", text)

    def test_participant_without_permission_is_forbidden(self) -> None:
        participant = _user(42, role=Role.PARTICIPANT)
        response = _client(participant).post(
            "/api/v1/admin/certificates/render",
            json={
                "event_title": "Тест",
                "event_date": "2026-11-28",
                "recipients": ["Иван Иванов"],
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_empty_recipients_rejected(self) -> None:
        admin = _user(9002, role=Role.ADMIN)
        response = _client(admin).post(
            "/api/v1/admin/certificates/render",
            json={"event_title": "Тест", "event_date": "2026-11-28", "recipients": ["  ", ""]},
        )
        self.assertEqual(response.status_code, 422)
