"""Annual counters and the ERA coefficient. Isolated SQLite, no bot, no scheduler."""
import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_current_user, get_session, get_settings
from app.api.v1.goals_2027 import clock
from app.api.v1.year_goals import router
from app.config import Settings
from app.database import Base
from app.database.goals_2027_models import EraIndexDay, YearGoal, YearGoalEntry
from app.database.models import LeadershipReport, Office, Task, User, UserOffice
from app.services import year_goals as year
from app.services.goals_2027_plan import POSITIONS, START, YEREVAN

SEATS = {2: "deputy", 3: "projects", 4: "projects_dep", 5: "press"}


class PaceTests(unittest.TestCase):
    goal = YearGoal(owner="chair", title="Чат", unit="участников", start=266, target=500)

    def test_first_day_is_not_a_failure_and_a_quarter_behind_is(self):
        self.assertGreaterEqual(year.pace(self.goal, 266, START)["score"], 98)
        spring = year.pace(self.goal, 266, date(2027, 4, 2))
        self.assertEqual((spring["score"], spring["state"]), (0, "late"))

    def test_plan_forecast_and_month(self):
        half = year.pace(self.goal, 383, date(2027, 7, 2))
        self.assertGreaterEqual(half["score"], 99)
        self.assertEqual(half["state"], "ok")
        self.assertAlmostEqual(half["forecast"], 500, delta=2)
        self.assertEqual(half["month"], 19)  # until the end of July
        self.assertIsNone(year.pace(self.goal, 280, date(2027, 1, 20))["forecast"])
        self.assertEqual(year.pace(self.goal, 500, date(2027, 2, 1))["state"], "done")


class YearGoalsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.db = AsyncSession(self.engine, expire_on_commit=False)
        self.now = datetime(2027, 1, 20, 12, tzinfo=YEREVAN)
        self.cfg = Settings(bot_token="0000000000:TEST_ONLY", feature_goals_2027="ALL", era_chair_user_id=1,
                            general_chat_id=-100500, goals_2027_appointments={seat: uid * 10 for uid, seat in SEATS.items()})
        self.users = {i: User(id=i, telegram_id=700 + i, first_name=f"Человек {i}", application_status="approved",
                              role="participant") for i in range(1, 7)}
        self.db.add_all(self.users.values())
        for uid, seat in SEATS.items():
            self.db.add(Office(id=uid, title=POSITIONS[seat][0]))
            self.db.add(UserOffice(id=uid * 10, office_id=uid, user_id=uid, starts_at=START, appointed_by=1))
        await self.db.commit()
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides = {get_session: lambda: self.db, get_settings: lambda: self.cfg,
                                    clock: lambda: self.now, get_current_user: lambda: self.actor}
        self.http = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.actor = self.users[1]

    async def asyncTearDown(self):
        await self.http.aclose()
        await self.db.close()
        await self.engine.dispose()

    async def board(self, uid=1):
        self.actor = self.users[uid]
        response = await self.http.get("/year-goals")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def put_in(self, uid, goal, amount, token="token-0001", note="Сделали"):
        self.actor = self.users[uid]
        return await self.http.post(f"/year-goals/{goal}/entries", json={"amount": amount, "note": note, "token": token})

    def goal(self, board, owner):
        return next(g for g in board["goals"] if g["owner"] == owner)

    async def test_any_leader_adds_to_the_common_counter_once(self):
        chat = self.goal(await self.board(), "chair")
        self.assertEqual((chat["value"], chat["target"], chat["draft"]), (266, 500, False))
        for uid in (3, 5):
            self.assertEqual((await self.put_in(uid, chat["id"], 7)).status_code, 200)
        await self.put_in(5, chat["id"], 7)  # the phone repeated the request
        self.assertEqual(self.goal(await self.board(5), "chair")["value"], 280)
        log = (await self.http.get(f"/year-goals/{chat['id']}")).json()
        self.assertEqual([p["amount"] for p in log["people"]], [7, 7])
        self.assertEqual(log["points"][-1], {"day": "2027-01-20", "value": 280})
        self.assertEqual({e["who"].strip(): e["can_remove"] for e in log["entries"]}, {"Человек 3": False, "Человек 5": True})

    async def test_rights(self):
        self.actor = self.users[6]
        self.assertEqual((await self.http.get("/year-goals")).status_code, 403)
        board = await self.board(3)
        mine = self.goal(board, "projects")
        self.assertTrue(mine["mine"] and mine["draft"] and mine["can_edit"])
        press, body = self.goal(board, "press"), {"title": "Охват", "unit": "", "start": 0, "target": 5}
        self.assertEqual((await self.http.put(f"/year-goals/{press['id']}", json=body)).status_code, 403)
        # The deputy has no goal yet: proposes one, the chair's deputy confirms it, and it is fixed.
        board = await self.board(4)
        self.assertEqual([m["owner"] for m in board["missing"]], ["projects_dep"])
        made = (await self.http.post("/year-goals", json={**body, "owner": "projects_dep"})).json()["id"]
        self.assertTrue(self.goal(await self.board(4), "projects_dep")["draft"])
        self.actor = self.users[2]
        self.assertEqual((await self.http.put(f"/year-goals/{made}", json=body)).status_code, 200)
        self.actor = self.users[4]
        self.assertEqual((await self.http.put(f"/year-goals/{made}", json=body)).status_code, 403)
        self.assertEqual((await self.http.delete(f"/year-goals/{made}")).status_code, 403)
        wrong = await self.http.post("/year-goals", json={**body, "owner": "projects_dep", "start": 9})
        self.assertEqual((wrong.status_code, wrong.json()["detail"]), (409, "Цель должна быть больше того, что есть сейчас."))

    async def test_author_or_chair_takes_back_and_a_removed_goal_stays_removed(self):
        goal = self.goal(await self.board(), "projects")["id"]
        await self.put_in(3, goal, 2)
        entry = await self.db.scalar(select(YearGoalEntry.id))
        self.actor = self.users[5]
        self.assertEqual((await self.http.delete(f"/year-goals/entries/{entry}")).status_code, 403)
        self.actor = self.users[1]
        self.assertEqual((await self.http.delete(f"/year-goals/entries/{entry}")).status_code, 200)
        self.assertEqual(self.goal(await self.board(), "projects")["value"], 0)
        self.assertEqual((await self.http.delete(f"/year-goals/{goal}")).status_code, 200)
        self.assertNotIn("projects", [g["owner"] for g in (await self.board())["goals"]])
        self.assertEqual((await self.put_in(3, goal, 1, "token-0009")).status_code, 409)

    async def test_bad_amounts(self):
        goal = self.goal(await self.board(), "projects")["id"]
        for amount in (0, -3, 1.5, "2", 10**12):
            self.assertEqual((await self.put_in(3, goal, amount)).status_code, 422)

    async def test_index_counts_only_what_is_known(self):
        first = (await self.board())["index"]
        parts = {p["key"]: p["value"] for p in first["parts"]}
        self.assertIsNone(parts["timing"])
        self.assertEqual(parts["reports"], 0)
        self.db.add(Task(id=1, title="В срок", description="", assignee_id=3, creator_id=1, status="completed",
                         deadline=self.now - timedelta(days=1), updated_at=self.now - timedelta(days=2)))
        for uid in (1, *SEATS):
            self.db.add(LeadershipReport(owner_id=uid, period_start=date(2027, 1, 11), period_end=date(2027, 1, 17),
                                         submitted_at=self.now))
        await self.db.commit()
        second = (await self.board())["index"]
        parts = {p["key"]: p["value"] for p in second["parts"]}
        self.assertEqual(parts["timing"], 100)
        self.assertGreater(parts["reports"], 0)
        self.assertGreater(second["value"], first["value"])

    async def test_hourly_job_matches_telegram_without_erasing_contributions(self):
        bot = SimpleNamespace(get_chat_member_count=AsyncMock(return_value=271))
        chat = self.goal(await self.board(), "chair")["id"]
        await self.db.commit()
        await year.sync_chat(self.db, bot, -100500, self.now)
        await self.put_in(3, chat, 5)
        self.assertEqual(self.goal(await self.board(), "chair")["value"], 276)
        await year.sync_chat(self.db, bot, -100500, self.now)
        await self.db.commit()
        self.assertEqual(self.goal(await self.board(), "chair")["value"], 271)
        self.assertEqual(await self.db.scalar(select(func.count(YearGoalEntry.id))), 2)
        factory = async_sessionmaker(self.engine, expire_on_commit=False)
        bot.get_chat_member_count.side_effect = RuntimeError("telegram is down")
        with self.assertLogs("app.services.year_goals", "WARNING"):
            await year.run(bot, self.cfg, factory)
        self.assertIsNotNone(await self.db.scalar(select(EraIndexDay)))


if __name__ == "__main__":
    unittest.main()
