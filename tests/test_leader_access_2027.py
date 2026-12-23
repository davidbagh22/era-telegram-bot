"""One tap appoints a candidate and opens the leader space; the end of the term closes it. No Telegram."""
from datetime import timedelta

from sqlalchemy import select

from app.api.v1.schemas import summarize_user
from app.database.goals_2027_models import LeadershipSeat
from app.database.models import AppSetting, Department, Task, UserDepartment, UserOffice
from app.database.recruitment_2027 import RecruitmentApplication, RecruitmentDelivery
from app.services import leader_access_2027 as access
from app.services import position_management_service as positions
from app.services.goals_2027_plan import POSITIONS, YEREVAN
from app.services.leaders_access_service import scopes
from tests.test_recruitment_2027 import NOW, RecruitmentApiTests as _Base

TODAY = NOW.astimezone(YEREVAN).date()


class LeaderAccessTests(_Base):
    # Only the fixtures are reused; the inherited cases run in their own module.
    async def candidate(self, uid=3, position="projects", status="approved"):
        app = RecruitmentApplication(campaign_id=1, user_id=uid, position=position, status=status, answers=[])
        self.db.add(app)
        await self.db.commit()
        return app.id

    async def appoint(self, app_id):
        return await self.api.post(f"/applications/{app_id}/appoint")

    async def test_one_tap_opens_role_department_tasks_and_welcome(self):
        self.db.add(Department(id=7, name="ЭРА | Проектная деятельность"))
        app_id = await self.candidate()
        await self.as_user(3)
        self.assertEqual((await self.appoint(app_id)).status_code, 403)
        await self.as_user(1)
        response = await self.appoint(app_id)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["tasks_created"], len(POSITIONS["projects"][1]))
        self.assertFalse(response.json()["department_missing"])
        user = self.users[3]
        self.assertTrue(summarize_user(user, self.cfg).is_leader)
        self.assertEqual(await access.seat_scopes(self.db, user, self.cfg, TODAY), {("department", 7)})
        self.assertIsNotNone(await self.db.scalar(select(UserDepartment).where(
            UserDepartment.user_id == 3, UserDepartment.department_id == 7)))
        self.assertEqual((await self.db.get(RecruitmentApplication, app_id)).status, "appointed")
        self.assertEqual(await self.db.scalar(select(RecruitmentDelivery.user_id).where(
            RecruitmentDelivery.kind == "welcome")), 3)
        self.assertEqual((await self.appoint(app_id)).status_code, 409)
        self.assertEqual((await self.appoint(await self.candidate(uid=4))).status_code, 409)  # the seat is taken
        self.assertEqual(self.users[4].role, "participant")

    async def test_ended_appointment_closes_only_what_the_seat_gave(self):
        self.db.add_all([Department(id=7, name="Проектная деятельность"), Department(id=8, name="Внешние связи")])
        self.db.add(UserDepartment(user_id=3, department_id=8, status="interested"))
        self.users[3].role = "activist"
        response = await self.appoint(await self.candidate())
        row = await self.db.get(UserOffice, response.json()["user_office_id"])
        await positions.end_appointment(self.db, row, ended_by_id=1)
        result = await access.reconcile(self.db, self.cfg, TODAY)
        await self.db.commit()
        self.assertEqual((result["closed"], result["released"]), (1, 1))
        self.assertEqual(self.users[3].role, "activist")
        self.assertEqual(set(await self.db.scalars(select(UserDepartment.department_id).where(
            UserDepartment.user_id == 3))), {8})
        self.assertEqual(await access.seat_scopes(self.db, self.users[3], self.cfg, TODAY), set())
        self.assertIsNone((await self.db.get(LeadershipSeat, "projects")).appointment_id)
        self.assertEqual(set(await self.db.scalars(select(Task.assignee_id))), {1})
        # The successor receives the waiting tasks instead of a second copy.
        again = await self.appoint(await self.candidate(uid=4))
        self.assertEqual((again.json()["handed_over"], again.json()["tasks_created"]),
                         (len(POSITIONS["projects"][1]), 0))
        self.assertEqual(set(await self.db.scalars(select(Task.assignee_id))), {4})

    async def test_ending_in_the_admin_section_closes_access_in_the_same_request(self):
        from app.api.v1.admin import end_appointment_endpoint, EndAppointmentIn
        response = await self.appoint(await self.candidate())
        self.assertEqual(self.users[3].role, "leader")
        await end_appointment_endpoint(response.json()["user_office_id"], EndAppointmentIn(), manager=self.users[1],
                                       session=self.db, settings=self.cfg, _rate_limit=None)
        self.assertEqual(self.users[3].role, "participant")

    async def test_term_expiry_closes_access_and_repeated_runs_change_nothing(self):
        await self.appoint(await self.candidate())
        self.assertEqual(await access.reconcile(self.db, self.cfg, TODAY), {"opened": 0, "closed": 0, "released": 0})
        self.assertEqual(self.users[3].role, "leader")
        await access.reconcile(self.db, self.cfg, TODAY + timedelta(days=366))
        self.assertEqual(self.users[3].role, "participant")

    async def test_admin_and_existing_leader_keep_their_roles(self):
        self.users[3].role, self.users[4].role = "admin", "leader"
        for uid, position in ((3, "projects"), (4, "press")):
            self.assertEqual((await self.appoint(await self.candidate(uid, position))).status_code, 200)
        await access.reconcile(self.db, self.cfg, TODAY + timedelta(days=366))
        self.assertEqual((self.users[3].role, self.users[4].role), ("admin", "leader"))
        self.assertFalse(list(await self.db.scalars(select(AppSetting.key).where(
            AppSetting.key.startswith(access.STATE)))))

    async def test_manual_demotion_is_respected_and_missing_department_is_reported(self):
        response = await self.appoint(await self.candidate(position="community_dep"))
        self.assertTrue(response.json()["department_missing"])
        self.users[3].role = "participant"
        await access.reconcile(self.db, self.cfg, TODAY)
        self.assertEqual(self.users[3].role, "participant")
        # The department appears later: rights open on the next run, without a new appointment.
        self.db.add(Department(id=9, name="Развитие сообщества"))
        await access.reconcile(self.db, self.cfg, TODAY)
        self.assertEqual(await access.seat_scopes(self.db, self.users[3], self.cfg, TODAY), {("department", 9)})

    async def test_seat_scope_reaches_the_shared_task_rights(self):
        self.db.add(Department(id=7, name="Проектная деятельность"))
        await self.appoint(await self.candidate())
        row = await self.db.scalar(select(UserOffice).where(UserOffice.user_id == 3))
        from datetime import date
        row.starts_at, row.ends_at = date.today(), None
        await self.db.commit()
        self.assertEqual(await scopes(self.db, self.users[3], self.cfg), {("department", 7)})
        self.assertEqual(await scopes(self.db, self.users[3], self.cfg, "broadcasts.create"), set())


for _name in [n for n in dir(_Base) if n.startswith("test_") and n not in vars(LeaderAccessTests)]:
    setattr(LeaderAccessTests, _name, None)
del _Base
