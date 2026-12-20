"""Isolated ASGI + SQLite coverage for 2027 selection. No Telegram calls."""
import unittest
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_current_user, get_session, get_settings
from app.api.v1.recruitment_2027 import clock, router
from app.config import Settings
from app.database import Base
from app.database.models import Office, User, UserOffice
from app.database.recruitment_2027 import RecruitmentApplication, RecruitmentCampaign, RecruitmentDelivery
from app.services import recruitment_2027 as r
from app.services.goals_2027_plan import POSITIONS

NOW = datetime(2027, 1, 12, 12, tzinfo=timezone.utc)
ANSWERS = [f"Ответ {i}" for i in range(1, 10)] + [""]


class RulesTests(unittest.TestCase):
    def test_criteria_sum_and_bands(self):
        self.assertEqual(sum(top for _, top in r.CRITERIA), 100)
        self.assertEqual(len(r.QUESTIONS), 10)
        self.assertEqual(r.band(85), "К назначению")
        self.assertEqual(r.band(70), "Дополнительное рассмотрение")
        self.assertTrue(r.band(55).startswith("Кадровый резерв"))
        self.assertTrue(r.band(54).startswith("Индивидуальные"))
        with self.assertRaises(r.RecruitmentError):
            r.validate_scores([11, 0, 0, 0, 0, 0, 0])

    def test_schedule_rules(self):
        opens = NOW
        with self.assertRaises(r.RecruitmentError):
            r.schedule_check(["projects"], opens, opens + timedelta(days=3))
        with self.assertRaises(r.RecruitmentError):
            r.schedule_check(["projects", "legal"], opens, opens + timedelta(days=8))
        r.schedule_check(["legal"], opens, opens + timedelta(days=8))


class RecruitmentApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False)
        self.db = self.factory()
        self.cfg = Settings(bot_token="0000000000:TEST_ONLY", feature_goals_2027="ALL", era_chair_user_id=1,
                            goals_2027_appointments={"people": 21}, general_chat_id=-100500)
        self.users = {i: User(id=i, telegram_id=900 + i, first_name=f"Человек {i}",
                              application_status="approved") for i in range(1, 7)}
        self.db.add_all(self.users.values())
        self.db.add(Office(id=2, title=POSITIONS["people"][0]))
        self.db.add(UserOffice(id=21, office_id=2, user_id=2, starts_at=date(2026, 1, 1), appointed_by=1))
        await self.db.commit()
        self.actor = self.users[1]
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_current_user] = lambda: self.actor
        app.dependency_overrides[get_settings] = lambda: self.cfg
        app.dependency_overrides[clock] = lambda: NOW

        async def isolated():
            yield self.db
            await self.db.commit()
        app.dependency_overrides[get_session] = isolated
        self.api = AsyncClient(transport=ASGITransport(app=app), base_url="http://test/recruitment-2027")

    async def asyncTearDown(self):
        await self.api.aclose()
        await self.db.close()
        await self.engine.dispose()

    async def as_user(self, uid):
        self.actor = self.users[uid]

    async def launch(self, positions=("projects", "press")):
        body = {"opens": (NOW - timedelta(days=1)).isoformat(), "closes": (NOW + timedelta(days=7)).isoformat(),
                "positions": list(positions)}
        shown = (await self.api.post("/preview", json=body)).json()
        self.assertEqual(shown["recipients"], 6)
        self.assertEqual(shown["unavailable"], 0)
        response = await self.api.post("/launch", json={**body, "key": shown["key"], "approved": True,
                                                         "confirm": True})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"], body, shown

    async def test_launch_requires_chair_matching_preview_and_runs_once(self):
        await self.as_user(3)
        body = {"opens": NOW.isoformat(), "closes": (NOW + timedelta(days=8)).isoformat(), "positions": ["press"]}
        self.assertEqual((await self.api.post("/preview", json=body)).status_code, 403)
        await self.as_user(1)
        cid, body, shown = await self.launch()
        again = await self.api.post("/launch", json={**body, "key": shown["key"], "approved": True, "confirm": True})
        self.assertEqual(again.status_code, 409)
        kinds = [d.kind for d in await self.db.scalars(select(RecruitmentDelivery))]
        self.assertEqual(kinds.count("group"), 1)
        self.assertEqual(kinds.count("invite"), 6)
        stats = (await self.api.get("/review")).json()["delivery"]
        self.assertEqual(stats, {"queued": 7})
        stopped = (await self.api.post(f"/campaigns/{cid}/cancel", json={"confirm": True})).json()
        self.assertEqual(stopped["stopped"], 7)

    async def test_application_flow_scores_recusal_and_decision(self):
        cid, *_ = await self.launch()
        await self.as_user(4)
        draft = await self.api.put("/applications/press", json={"campaign_id": cid, "answers": ANSWERS[:3]})
        self.assertEqual(draft.json()["status"], "draft")
        missing = await self.api.put("/applications/press", json={"campaign_id": cid, "answers": ANSWERS[:3],
                                                                   "submit": True, "terms": True, "consent": True})
        self.assertEqual(missing.status_code, 409)
        no_consent = await self.api.put("/applications/press", json={"campaign_id": cid, "answers": ANSWERS,
                                                                      "submit": True, "terms": True})
        self.assertEqual(no_consent.status_code, 409)
        sent = await self.api.put("/applications/press", json={"campaign_id": cid, "answers": ANSWERS,
                                                                "submit": True, "terms": True, "consent": True})
        self.assertEqual(sent.json()["status"], "submitted")
        app_id = sent.json()["id"]
        card = await self.db.scalar(select(RecruitmentDelivery).where(RecruitmentDelivery.kind == "chair_card"))
        self.assertEqual(card.user_id, 1)
        self.assertIn("Ответ 9", card.text)
        duplicate = await self.api.put("/applications/press", json={"campaign_id": cid, "answers": ANSWERS})
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual((await self.api.get("/review")).status_code, 403)  # applicants never see the queue

        await self.as_user(2)  # people lead reviews, cannot decide
        ok = await self.api.post(f"/applications/{app_id}/review",
                                 json={"status": "interview", "scores": [9, 13, 12, 12, 18, 13, 9]})
        self.assertEqual(ok.status_code, 200, ok.text)
        denied = await self.api.post(f"/applications/{app_id}/review", json={"status": "approved", "feedback": "x"})
        self.assertEqual(denied.status_code, 409)
        await self.api.post(f"/applications/{app_id}/review", json={"recused": True})
        hidden = (await self.api.get("/review")).json()["items"][0]
        self.assertTrue(hidden["recused"])
        self.assertEqual(hidden["answers"], [])
        self.assertIsNone(hidden["total"])

        await self.as_user(4)
        practice = await self.api.post(f"/applications/{app_id}/practice", json={"text": "План на страницу"})
        self.assertEqual(practice.status_code, 200)

        await self.as_user(1)
        item = (await self.api.get("/review")).json()["items"][0]
        self.assertEqual(item["total"], 86)
        self.assertEqual(item["band"], "К назначению")
        no_reason = await self.api.post(f"/applications/{app_id}/review", json={"status": "approved"})
        self.assertEqual(no_reason.status_code, 409)
        done = await self.api.post(f"/applications/{app_id}/review",
                                   json={"status": "approved", "feedback": "Сильный план, начинаем с 1 февраля."})
        self.assertEqual(done.status_code, 200)
        kinds = {d.kind for d in await self.db.scalars(select(RecruitmentDelivery).where(
            RecruitmentDelivery.user_id == 4))}
        self.assertTrue({"practice", "decision"} <= kinds)
        await self.as_user(2)
        overwrite = await self.api.post(f"/applications/{app_id}/review", json={"status": "recommended"})
        self.assertEqual(overwrite.status_code, 409)
        await self.as_user(1)
        xlsx = await self.api.get("/review.xlsx")
        self.assertEqual(xlsx.status_code, 200)
        self.assertTrue(xlsx.content.startswith(b"PK"))

    async def test_reserve_needs_consent_and_referral_invites_once(self):
        cid, *_ = await self.launch()
        await self.as_user(4)
        app_id = (await self.api.put("/applications/projects", json={
            "campaign_id": cid, "answers": ANSWERS, "submit": True, "terms": True, "consent": True})).json()["id"]
        await self.as_user(1)
        refused = await self.api.post(f"/applications/{app_id}/review", json={"status": "reserve", "feedback": "x"})
        self.assertEqual(refused.status_code, 409)
        await self.as_user(4)
        await self.api.put("/applications/press", json={"campaign_id": cid, "answers": ANSWERS, "submit": True,
                                                         "terms": True, "consent": True, "reserve_consent": True})
        press = await self.db.scalar(select(RecruitmentApplication.id).where(RecruitmentApplication.position == "press"))
        await self.as_user(1)
        for status in ("reserve", "approved"):
            ok = await self.api.post(f"/applications/{press}/review", json={"status": status, "feedback": status})
            self.assertEqual(ok.status_code, 200, ok.text)
        decisions = list(await self.db.scalars(select(RecruitmentDelivery).where(
            RecruitmentDelivery.kind == "decision", RecruitmentDelivery.user_id == 4)))
        self.assertEqual(len(decisions), 2)
        for author in (3, 5):
            await self.as_user(author)
            ok = await self.api.post("/recommend", json={"campaign_id": cid, "position": "press", "user_id": 2})
            self.assertEqual(ok.status_code, 200)
        again = await self.api.post("/recommend", json={"campaign_id": cid, "position": "press", "user_id": 2})
        self.assertEqual(again.status_code, 409)
        refs = list(await self.db.scalars(select(RecruitmentDelivery).where(RecruitmentDelivery.kind == "referral")))
        self.assertEqual(len(refs), 1)

    async def test_scheduled_campaign_stays_silent_until_it_opens(self):
        await self.launch(("press",))
        campaign = await self.db.get(RecruitmentCampaign, 1)
        campaign.opens = NOW + timedelta(hours=3)
        await self.db.commit()
        self.cfg.recruitment_2027_delivery_enabled = True
        bot = SimpleNamespace(send_message=AsyncMock(side_effect=AssertionError("no send")))
        self.assertEqual(await r.deliver_due(self.factory, bot, self.cfg, now=NOW), 0)
        campaign.opens = NOW - timedelta(minutes=1)
        await self.db.commit()

        async def fake(*args, **kwargs):
            return SimpleNamespace(sent=True, status="sent", error_code=None)
        with patch("app.services.notification_service.safe_send_once", fake):
            self.assertGreater(await r.deliver_due(self.factory, bot, self.cfg, now=NOW), 0)

    async def test_delivery_outbox_is_off_by_default_and_never_replays_uncertain(self):
        await self.launch(("press",))
        bot = SimpleNamespace(send_message=AsyncMock(side_effect=AssertionError("no send")))
        self.assertEqual(await r.deliver_due(self.factory, bot, self.cfg, now=NOW), 0)
        self.cfg.recruitment_2027_delivery_enabled = True
        results = iter([SimpleNamespace(sent=True, status="sent", error_code=None),
                        SimpleNamespace(sent=False, status="failed", error_code="blocked"),
                        SimpleNamespace(sent=False, status="unknown", error_code="timeout")]
                       + [SimpleNamespace(sent=True, status="sent", error_code=None)] * 4)

        async def fake(*args, **kwargs):
            return next(results)
        with patch("app.services.notification_service.safe_send_once", fake):
            self.assertEqual(await r.deliver_due(self.factory, bot, self.cfg, now=NOW), 5)
        stats = await r.delivery_stats(self.db, 1)
        self.assertEqual(stats, {"sent": 5, "failed": 1, "uncertain": 1})
        self.assertEqual(await r.retry_failed(self.db, 1), 1)
        await self.db.commit()
        statuses = [d.status for d in await self.db.scalars(select(RecruitmentDelivery))]
        self.assertEqual(statuses.count("queued"), 1)
        self.assertEqual(statuses.count("uncertain"), 1)

    async def test_closed_campaign_and_occupied_role(self):
        body = {"opens": (NOW - timedelta(days=1)).isoformat(), "closes": (NOW + timedelta(days=7)).isoformat(),
                "positions": ["people"]}
        shown = (await self.api.post("/preview", json=body)).json()
        cid = (await self.api.post("/launch", json={**body, "key": shown["key"], "approved": True,
                                                     "confirm": True})).json()["id"]
        await self.as_user(4)
        taken = await self.api.put("/applications/people", json={"campaign_id": cid, "answers": ANSWERS})
        self.assertEqual(taken.status_code, 409)
        resp = await self.api.get("http://test/recruitment-2027")
        self.assertEqual(resp.status_code, 200, resp.text)
        board = resp.json()
        self.assertFalse(next(v for v in board["roles"] if v["key"] == "people")["vacant"])
        self.assertEqual(await self.db.scalar(select(RecruitmentApplication.id)), None)

    async def test_bot_saves_each_answer_as_draft_then_submits_with_consent(self):
        from aiogram.fsm.context import FSMContext
        from aiogram.fsm.storage.base import StorageKey
        from aiogram.fsm.storage.memory import MemoryStorage

        from app.handlers import recruitment_2027 as bot_form
        cid, *_ = await self.launch(("press",))
        user = self.users[4]
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=904, user_id=904))
        message = SimpleNamespace(answer=AsyncMock(), edit_reply_markup=AsyncMock())
        call = SimpleNamespace(data=f"r27:go:{cid}:press", message=message, answer=AsyncMock())
        with patch.object(bot_form, "datetime", SimpleNamespace(now=lambda tz=None: NOW)):
            await bot_form.begin(call, user, self.cfg, self.db, state)
            for i, text in enumerate(ANSWERS):
                await bot_form.answer(SimpleNamespace(text=text or "-", answer=AsyncMock()), user, self.cfg,
                                      self.db, state)
                if i == 2:
                    saved = await self.db.scalar(select(RecruitmentApplication))
                    self.assertEqual(saved.status, "draft")
                    self.assertEqual(saved.answers[2], "Ответ 3")
            send = SimpleNamespace(data="r27:send", message=message, answer=AsyncMock())
            await bot_form.send(send, user, self.cfg, self.db, state)
        saved = await self.db.scalar(select(RecruitmentApplication))
        await self.db.refresh(saved)
        self.assertEqual(saved.status, "submitted")
        self.assertTrue(saved.consent and saved.terms)
        self.assertEqual(saved.answers[9], "")



class TorWordingTests(unittest.TestCase):
    def test_texts_follow_tor_and_personalize(self):
        group, personal = r.texts(["community"], NOW + timedelta(days=7))
        self.assertTrue(group.startswith("Кто возьмёт на себя следующее направление ЭРА?"))
        self.assertIn("Руководитель департамента развития сообщества", group)
        self.assertNotIn("Пресс", group)
        named = r.personalize(personal, SimpleNamespace(first_name="Анна"))
        self.assertTrue(named.startswith("Анна, какую задачу"))
        self.assertTrue(r.personalize(personal, SimpleNamespace(first_name="")).startswith("Какую задачу"))

    def test_practice_marks_scale_and_round_only_total(self):
        self.assertAlmostEqual(r.practice_points([2, 2, 1]), 50 / 3)
        self.assertEqual(r.total([9, 13, 12, 12, 50 / 3, 13, 9]), 85)
        with self.assertRaises(r.RecruitmentError):
            r.practice_points([3, 0, 0])


class OutboxSwitchTests(unittest.TestCase):
    def test_kinds_follow_their_own_switch(self):
        cfg = Settings(bot_token="0000000000:TEST_ONLY")
        self.assertEqual(r.allowed_kinds(cfg), ())
        cfg.goals_2027_reminders_enabled = True
        self.assertEqual(set(r.allowed_kinds(cfg)), {"welcome", "risk", "council_task"})
        cfg.goals_2027_reminders_enabled, cfg.recruitment_2027_delivery_enabled = False, True
        self.assertNotIn("risk", r.allowed_kinds(cfg))
