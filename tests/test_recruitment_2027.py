"""Isolated ASGI + SQLite coverage for 2027 selection. No Telegram calls."""
import io
import unittest
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_current_user, get_session, get_settings
from app.api.v1.recruitment_2027 import clock, router
from app.config import Settings
from app.database import Base
from app.database.models import Office, User, UserOffice
from app.database.recruitment_2027 import RecruitmentApplication, RecruitmentCampaign, RecruitmentDelivery
from app.database.system_models import NotificationDelivery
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
                            goals_2027_appointments={"people": 21}, general_chat_id=-100500,
                            bot_username="ERA_test_bot")
        self.users = {i: User(id=i, telegram_id=900 + i, first_name=f"Человек {i}",
                              application_status="approved") for i in range(1, 7)}
        self.db.add_all(self.users.values())
        self.db.add(Office(id=2, title=POSITIONS["people"][0]))
        self.db.add(UserOffice(id=21, office_id=2, user_id=2, starts_at=date.today() - timedelta(days=30), appointed_by=1))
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
        doc = await self.db.scalar(select(RecruitmentDelivery).where(RecruitmentDelivery.kind == "chair_doc"))
        self.assertEqual((doc.user_id, doc.chat_id, doc.status, doc.application_id), (1, 901, "queued", app_id))
        self.assertEqual(doc.text, "")  # answers live only in the application, never in the outbox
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

    async def test_refused_by_limit_is_repeated_and_restart_loses_nothing(self):
        self.cfg.goals_2027_reminders_enabled = self.cfg.recruitment_2027_delivery_enabled = True
        self.db.add_all([RecruitmentDelivery(delivery_key=f"space:{k}", chat_id=903, user_id=3, kind="space", text=k,
                                             status=status) for k, status in
                         (("limit", "queued"), ("lost", "sending"), ("unknown", "sending"), ("done", "sending"))])
        self.db.add(RecruitmentDelivery(delivery_key="r27:1:invite:3", chat_id=903, user_id=3, kind="invite",
                                        text="old", status="sending"))
        for k, status in (("unknown", "pending"), ("done", "sent")):
            self.db.add(NotificationDelivery(delivery_key=f"space:{k}", chat_id=903, notification_type="x",
                                             status=status, payload_hash="x"))
        await self.db.commit()
        long_ago = datetime.now(timezone.utc) - timedelta(hours=1)
        await self.db.execute(update(RecruitmentDelivery).values(updated_at=long_ago))
        await self.db.commit()
        calls, now = [], datetime.now(timezone.utc)

        async def fake(_bot, _settings, _chat, text, **_):
            calls.append(text)
            if text == "limit" and calls.count("limit") == 1:
                return SimpleNamespace(sent=False, status="failed", error_code="telegram_retry_after")
            return SimpleNamespace(sent=True, status="sent", error_code=None)

        async def states():
            self.db.expire_all()
            return {d.text: d.status for d in await self.db.scalars(select(RecruitmentDelivery))}
        with patch("app.services.notification_service.safe_send_once", fake):
            await r.deliver_due(self.factory, None, self.cfg, now=now)
            self.assertEqual(await states(), {"limit": "queued", "lost": "sent", "unknown": "uncertain", "done": "sent",
                                              "old": "uncertain"})
            await r.deliver_due(self.factory, None, self.cfg, now=now + timedelta(minutes=1))
            self.assertEqual(calls.count("limit"), 1)  # waits before the next attempt
            await r.deliver_due(self.factory, None, self.cfg, now=now + timedelta(minutes=3))
        self.assertEqual((await states())["limit"], "sent")
        self.assertEqual(sorted(calls), ["limit", "limit", "lost"])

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
        user.username = "anna_test"
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=904, user_id=904))
        message = SimpleNamespace(answer=AsyncMock(), edit_reply_markup=AsyncMock())

        def call(data):
            return SimpleNamespace(data=data, message=message, answer=AsyncMock())
        with patch.object(bot_form, "now", lambda: NOW):
            await bot_form.begin(call(f"r27:form:{cid}:press"), user, self.cfg, self.db, state)
            self.assertIn("Руководитель пресс-службы", message.answer.await_args_list[0].args[0])
            self.assertIn("Вопрос 1 из 10", message.answer.await_args.args[0])
            too_long = SimpleNamespace(text="я" * (r.ANSWER_LIMIT + 1), answer=AsyncMock())
            await bot_form.answer(too_long, user, self.cfg, self.db, state)
            self.assertIn("Сократи", too_long.answer.await_args_list[0].args[0])
            self.assertEqual(too_long.answer.await_args_list[1].args[0], too_long.text)  # text kept for editing
            self.assertIsNone(await self.db.scalar(select(RecruitmentApplication)))
            for i, text in enumerate(ANSWERS[:9]):
                await bot_form.answer(SimpleNamespace(text=text, answer=message.answer), user, self.cfg, self.db,
                                      state)
                if i == 2:
                    saved = await self.db.scalar(select(RecruitmentApplication))
                    self.assertEqual((saved.status, saved.answers[2]), ("draft", "Ответ 3"))
            self.assertIn("Вопрос 10 из 10", message.answer.await_args.args[0])
            await bot_form.skip(call(f"r27:skip:{cid}:press"), user, self.cfg, self.db, state)
            shown = "\n".join(c.args[0] for c in message.answer.await_args_list)
            self.assertIn("Проверь анкету", shown)
            self.assertIn("@anna_test", shown)
            self.assertIn("Ответ 9", shown)
            # Edit answer 2 from the review, then come back to the review, not to question 3.
            await bot_form.edit_one(call(f"r27:q:{cid}:press:1"), user, self.cfg, self.db, state)
            await bot_form.answer(SimpleNamespace(text="Новый ответ 2", answer=message.answer), user, self.cfg,
                                  self.db, state)
            self.assertEqual(message.answer.await_args.args[0], "Всё верно?")
            # Both consents are required and separate; reserve stays off by default.
            refused = call(f"r27:send:{cid}:press:100")
            await bot_form.send(refused, user, self.cfg, self.db, state)
            self.assertTrue(refused.answer.await_args.kwargs.get("show_alert"))
            await bot_form.send(call(f"r27:send:{cid}:press:110"), user, self.cfg, self.db, state)
            twice = call(f"r27:send:{cid}:press:110")
            await bot_form.send(twice, user, self.cfg, self.db, state)
            self.assertTrue(twice.answer.await_args.kwargs.get("show_alert"))
        saved = await self.db.scalar(select(RecruitmentApplication))
        await self.db.refresh(saved)
        self.assertEqual(saved.status, "submitted")
        self.assertTrue(saved.consent and saved.terms and not saved.reserve_consent)
        self.assertEqual((saved.answers[1], saved.answers[9]), ("Новый ответ 2", ""))
        self.assertEqual(saved.snapshot["username"], "anna_test")
        self.assertIn(f"Заявка №{saved.id:03d} принята", message.answer.await_args.args[0])
        docs = list(await self.db.scalars(select(RecruitmentDelivery).where(RecruitmentDelivery.kind == "chair_doc")))
        self.assertEqual(len(docs), 1)

    async def test_mini_app_draft_revision_limits_and_name(self):
        cid, *_ = await self.launch(("projects_dep", "projects"))
        await self.as_user(5)
        first = (await self.api.put("/applications/projects_dep", json={"campaign_id": cid, "answers": ["a"],
                                                                         "revision": 0})).json()
        stale = await self.api.put("/applications/projects_dep", json={"campaign_id": cid, "answers": ["old"],
                                                                        "revision": 0})
        self.assertEqual(stale.status_code, 409)
        self.assertIn("другом устройстве", stale.json()["detail"])
        long = await self.api.put("/applications/projects_dep", json={
            "campaign_id": cid, "answers": ["x" * (r.ANSWER_LIMIT + 1)], "revision": first["revision"]})
        self.assertEqual(long.status_code, 409)
        sent = await self.api.put("/applications/projects_dep", json={
            "campaign_id": cid, "answers": ANSWERS, "revision": first["revision"], "name": " Анна  Арамян ",
            "submit": True, "terms": True, "consent": True})
        self.assertEqual(sent.status_code, 200, sent.text)
        app = await self.db.get(RecruitmentApplication, sent.json()["id"])
        self.assertEqual((app.position, app.snapshot["name"]), ("projects_dep", "Анна Арамян"))
        # A deputy application never creates a head application.
        self.assertEqual(await self.db.scalar(select(RecruitmentApplication.id).where(
            RecruitmentApplication.position == "projects")), None)

    async def test_missing_recipient_keeps_job_until_configured(self):
        cid, *_ = await self.launch(("press",))
        self.cfg.era_chair_user_id = None
        await self.as_user(4)
        sent = await self.api.put("/applications/press", json={"campaign_id": cid, "answers": ANSWERS,
                                                                "submit": True, "terms": True, "consent": True})
        self.assertEqual(sent.status_code, 200, sent.text)
        doc = await self.db.scalar(select(RecruitmentDelivery).where(RecruitmentDelivery.kind == "chair_doc"))
        self.assertEqual(doc.status, "setup")
        self.cfg.era_chair_user_id = 1
        bot = SimpleNamespace()
        calls = []

        async def fake(bot, settings, chat_id, text, **kw):
            calls.append((chat_id, text, kw["document"].filename, kw["document"].data))
            return SimpleNamespace(sent=True, status="sent", error_code=None, message_id=77)
        with patch("app.services.notification_service.safe_send_once", fake):
            self.assertEqual(await r.deliver_documents(self.factory, bot, self.cfg, NOW), 1)
            self.assertEqual(await r.deliver_documents(self.factory, bot, self.cfg, NOW), 0)
        await self.db.refresh(doc)
        self.assertEqual((doc.status, doc.message_id, doc.chat_id), ("sent", 77, 901))
        chat_id, caption, name, data = calls[0]
        self.assertEqual(chat_id, 901)
        self.assertIn("Руководитель пресс-службы", caption)
        self.assertIn("Ник не указан", caption)
        self.assertTrue(name.startswith(f"ERA_2027_{doc.application_id:03d}_") and name.endswith("_press.pdf"))
        self.assertTrue(data.startswith(b"%PDF"))

    async def test_document_retry_after_and_uncertain_are_not_duplicated(self):
        cid, *_ = await self.launch(("press",))
        await self.as_user(4)
        await self.api.put("/applications/press", json={"campaign_id": cid, "answers": ANSWERS, "submit": True,
                                                         "terms": True, "consent": True})
        results = iter([SimpleNamespace(sent=False, status="failed", error_code="telegram_retry_after"),
                        SimpleNamespace(sent=False, status="uncertain", error_code="telegram_network")])
        keys = []

        async def fake(bot, settings, chat_id, text, **kw):
            keys.append(kw["delivery_key"])
            return next(results)
        with patch("app.services.notification_service.safe_send_once", fake):
            await r.deliver_documents(self.factory, None, self.cfg, NOW)
            await r.deliver_documents(self.factory, None, self.cfg, NOW)  # back-off: not yet
            await r.deliver_documents(self.factory, None, self.cfg, NOW + timedelta(minutes=3))
            await r.deliver_documents(self.factory, None, self.cfg, NOW + timedelta(minutes=30))
        self.assertEqual(len(keys), 2)
        self.assertNotEqual(keys[0], keys[1])
        doc = await self.db.scalar(select(RecruitmentDelivery).where(RecruitmentDelivery.kind == "chair_doc"))
        await self.db.refresh(doc)
        self.assertEqual(doc.status, "uncertain")
        await self.as_user(4)
        self.assertEqual((await self.api.post(f"/applications/{doc.application_id}/redeliver",
                                              json={"confirm": True})).status_code, 403)
        await self.as_user(1)
        queue = (await self.api.get("/review")).json()
        self.assertEqual(queue["documents"]["counts"], {"Требуется проверка": 1})
        self.assertEqual(queue["items"][0]["document"]["label"], "Требуется проверка")
        pdf = await self.api.get(f"/applications/{doc.application_id}/pdf")
        self.assertEqual((pdf.status_code, pdf.content[:4]), (200, b"%PDF"))
        ok = await self.api.post(f"/applications/{doc.application_id}/redeliver", json={"confirm": True})
        self.assertEqual(ok.status_code, 200)
        await self.db.refresh(doc)
        self.assertEqual(doc.status, "queued")

    async def test_extend_running_campaign_keeps_number_and_never_resends(self):
        cid, *_ = await self.launch(("projects", "press"))
        rows = list(await self.db.scalars(select(RecruitmentDelivery).where(RecruitmentDelivery.kind == "invite")))
        rows[0].status = "sent"
        await self.db.commit()
        body = {"positions": ["projects_dep", "external_dep"]}
        await self.as_user(2)
        self.assertEqual((await self.api.post(f"/campaigns/{cid}/extend", json=body)).status_code, 403)
        await self.as_user(1)
        shown = (await self.api.post(f"/campaigns/{cid}/extend", json=body)).json()
        self.assertEqual(shown["added"], ["projects_dep", "external_dep"])
        self.assertEqual(shown["queued"], len(rows))  # the group post and the unsent invitations
        done = await self.api.post(f"/campaigns/{cid}/extend", json={**body, "key": shown["key"]})
        self.assertEqual(done.status_code, 200, done.text)
        campaign = await self.db.get(RecruitmentCampaign, cid)
        await self.db.refresh(campaign)
        self.assertEqual(campaign.positions, ["projects", "projects_dep", "external_dep", "press"])
        for row in await self.db.scalars(select(RecruitmentDelivery).where(RecruitmentDelivery.kind == "invite")):
            await self.db.refresh(row)
            if row.id == rows[0].id:
                self.assertNotIn("Внешние связи", row.text)  # delivered text stays as it was
            else:
                self.assertIn("Внешние связи — заместитель руководителя", row.text)
                self.assertEqual(row.payload["buttons"][0][0]["text"], "Подать заявку")
        board = (await self.api.get("http://test/recruitment-2027")).json()
        self.assertEqual([m["label"] for m in board["menu"]], ["Проектная деятельность", "Внешние связи",
                                                                "Пресс-служба"])


class TorWordingTests(unittest.TestCase):
    def test_invitation_follows_new_tor(self):
        closes = datetime(2026, 12, 30, 16, tzinfo=timezone.utc)
        full = ["projects", "projects_dep", "external", "external_dep", "community", "community_dep", "press",
                "people", "secretary"]
        group, personal = r.texts(full, closes)
        self.assertTrue(group.startswith("<b>Открыт набор в руководящую команду «ЭРЫ» на 2027 год</b>"))
        self.assertIn("В трёх департаментах открыты должности <b>руководителей и их заместителей</b>", personal)
        self.assertIn("<b>Также в команду нужны</b>", personal)
        self.assertIn("• Ответственный секретарь Совета «ЭРА»", personal)
        self.assertIn("<b>Заявки принимаем до 30 декабря, 20:00 по Еревану.</b>", personal)
        self.assertNotIn("/recruit", personal + group)
        named = r.personalize(personal, SimpleNamespace(first_name="Давид"))
        self.assertTrue(named.startswith("<b>Давид, хочешь войти в руководящую команду «ЭРЫ»?</b>"))
        self.assertTrue(r.personalize(personal, SimpleNamespace(first_name="")).startswith(
            "<b>Хочешь войти в руководящую команду «ЭРЫ»?</b>"))
        self.assertEqual(r.personalize(personal, SimpleNamespace(first_name="<A&B>"))[:20], "<b>&lt;A&amp;B&gt;, ")
        partial, _ = r.texts(["community_dep", "press"], closes)
        self.assertIn("• Развитие сообщества — заместитель руководителя", partial)
        self.assertNotIn("Проектная", partial)
        self.assertEqual(r.buttons(5, group=False), [[{"text": "Подать заявку", "callback_data": "r27:apply:5"}],
                                                     [{"text": "О должностях", "callback_data": "r27:roles:5"}]])

    def test_nine_positions_and_cards(self):
        keys = [k for k in r.ROLE_INFO if k != "legal"]
        self.assertEqual(len(keys), 9)
        self.assertNotIn("deputy", keys)
        projects = r.card("projects")
        self.assertEqual(projects["meta"], "5–7 часов в неделю · Срок полномочий — один год")
        self.assertEqual(len(projects["goals"]), 4)
        deputy = r.card("external_dep")
        self.assertEqual(deputy["title"], "Заместитель руководителя департамента внешних связей")
        self.assertIn("обсудим на собеседовании", deputy["meta"])
        self.assertEqual(deputy["goals"], [])
        self.assertIn("согласуешь с руководителем", deputy["note"])
        self.assertEqual([m["label"] for m in r.menu(keys)][:3],
                         ["Проектная деятельность", "Внешние связи", "Развитие сообщества"])
        self.assertEqual(r.menu(["legal"]), [{"label": r.LEGAL_TITLE, "positions": ["legal"]}])

    def test_pdf_keeps_full_answers_and_symbols(self):
        import pypdf

        from app.services import recruitment_pdf as pdf
        long = ("Абзац один <тег> & символы. " * 40 + "\n\nՀայերեն տեքստ https://example.org/a?b=1&c=2 ") * 2
        answers = [long[:r.ANSWER_LIMIT]] * 9 + [""]
        data = pdf.render(application_id=1, name="Анна Арамян", username="example_candidate",
                          position_title=r.title("projects"), submitted_at=NOW, questions=r.QUESTIONS,
                          answers=answers, terms=True, consent=True, reserve=False)
        reader = pypdf.PdfReader(io.BytesIO(data))
        text = "".join(p.extract_text() for p in reader.pages).replace("\n", " ")
        self.assertGreater(len(reader.pages), 3)
        self.assertIn(f"1 / {len(reader.pages)}", text)
        self.assertIn("<тег> & символы", text)
        self.assertIn("Без ответа", text)
        self.assertIn("Резерв — нет", text)
        self.assertNotIn("ОБРАЗЕЦ", text)
        self.assertEqual(pdf.filename(1, "Анна Арамян", "projects"), "ERA_2027_001_Анна_Арамян_projects.pdf")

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
        self.assertEqual(set(r.allowed_kinds(cfg)), {"welcome", "risk", "council_task", "space"})
        cfg.goals_2027_reminders_enabled, cfg.recruitment_2027_delivery_enabled = False, True
        self.assertNotIn("risk", r.allowed_kinds(cfg))
