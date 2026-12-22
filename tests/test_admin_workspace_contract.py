from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend" / "src"


class AdminWorkspaceContractTests(unittest.TestCase):
    def test_elevated_roles_do_not_replace_personal_miniapp_on_start(self) -> None:
        app = (FRONTEND / "app" / "App.tsx").read_text(encoding="utf-8")
        profile = (FRONTEND / "screens" / "ProfileScreen.tsx").read_text(encoding="utf-8")
        self.assertIn("const [inWorkspace, setInWorkspace] = useState(false)", app)
        self.assertIn('isAdmin ? "Управление ЭРА" : "Панель"', profile)
        self.assertIn("onEnterWorkspace", app)

    def test_admin_analytics_is_the_single_start_surface(self) -> None:
        nav = (FRONTEND / "components" / "AdminBottomNav.tsx").read_text(encoding="utf-8")
        screen = (FRONTEND / "screens" / "AdminScreen.tsx").read_text(encoding="utf-8")
        home = (FRONTEND / "screens" / "admin" / "AdminAnalyticsHome.tsx").read_text(encoding="utf-8")
        hub = (FRONTEND / "screens" / "admin" / "AdminAnalyticsHubScreen.tsx").read_text(encoding="utf-8")

        self.assertNotIn('label: "Контроль"', nav)
        self.assertNotIn('"control"', nav)
        self.assertNotIn("ControlSection", screen)
        self.assertNotIn("AdminMaintenanceScreen", screen)
        self.assertNotIn("CONTROL_SECTIONS", screen)
        self.assertFalse((FRONTEND / "screens" / "admin" / "AdminOverviewScreen.tsx").exists())
        self.assertIn("{detailsOpen && <AdminDashboardScreen />}", hub)
        self.assertNotIn("<SystemPanel />", home)
        self.assertIn('title="Аналитика"', home)
        self.assertIn("<AdminAttentionCard", home)
        self.assertIn("<AdminAnalyticsHome", screen)

    def test_attention_rows_open_concrete_resolvers(self) -> None:
        """«Нужно внимание» must not dump admins on a section menu."""
        attention = (FRONTEND / "screens" / "admin" / "AdminAttentionCard.tsx").read_text(encoding="utf-8")
        screen = (FRONTEND / "screens" / "AdminScreen.tsx").read_text(encoding="utf-8")
        events = (FRONTEND / "screens" / "admin" / "AdminEventsScreen.tsx").read_text(encoding="utf-8")
        projects = (FRONTEND / "screens" / "admin" / "AdminProjectsScreen.tsx").read_text(encoding="utf-8")

        for key in ("projects_review", "events_pending", "activity_results", "event_waitlist", "attendance_proofs"):
            self.assertIn(f"{key}:", attention, key)
        self.assertIn('key === "projects_review") openTool("projects", { projects: { section: "moderation" } })', screen)
        self.assertIn('key === "events_pending") openEvents({ section: "moderation" })', screen)
        self.assertIn('key === "activity_results") openEvents({ section: "activities", activitiesMode: "review" })', screen)
        self.assertIn('key === "event_waitlist") openEvents({ section: "operations" })', screen)
        # Attention + event-card use openAttendanceProofs; general queue still clears via openTool.
        self.assertIn('key === "attendance_proofs") openAttendanceProofs()', screen)
        self.assertIn("const openAttendanceProofs = (eventId?: number) =>", screen)
        self.assertIn('if (tool === "attendance-proofs") setAttendanceProofEventId(null)', screen)
        self.assertIn("initialSection", events)
        self.assertIn("initialActivitiesMode", events)
        self.assertIn("initialSection", projects)

    def test_leader_media_request_panel_is_explicit_and_filters_past(self) -> None:
        panel = (FRONTEND / "screens" / "leader" / "LeaderMediaRequestPanel.tsx").read_text(encoding="utf-8")
        button = (FRONTEND / "components" / "MediaRequestButton.tsx").read_text(encoding="utf-8")
        self.assertIn("isMediaCandidate", panel)
        self.assertIn("defaultOpen", panel)
        self.assertIn("заказ материала, не пост в канал", panel)
        self.assertIn("Заказать медиа команде", button)
        self.assertIn("1. Пакет", button)
        self.assertIn("3. Отправить в Медиа", button)

    def test_appoint_leader_keeps_selected_user_for_expected_role(self) -> None:
        appoint = (FRONTEND / "screens" / "admin" / "AdminAppointLeaderScreen.tsx").read_text(
            encoding="utf-8"
        )
        self.assertIn("setSelectedUser", appoint)
        self.assertIn("expected_role: selectedUser.role", appoint)
        self.assertNotIn("candidates.find((item) => item.id === userId)", appoint)
        self.assertIn("Выбран:", appoint)

    def test_admin_navigation_keeps_only_operational_destinations(self) -> None:
        nav = (FRONTEND / "components" / "AdminBottomNav.tsx").read_text(encoding="utf-8")
        for label in ["Аналитика", "События", "Рассылки", "Люди", "Команда"]:
            self.assertIn(f'label: "{label}"', nav)
        self.assertIn("repeat(${GROUPS.length}, minmax(0, 1fr))", nav)
        for label in ["Контроль", "Обслуживание", "Главная", "Задачи"]:
            self.assertNotIn(f'label: "{label}"', nav)

    def test_leader_overview_uses_task_status_labels(self) -> None:
        overview = (FRONTEND / "screens" / "leader" / "OverviewTab.tsx").read_text(encoding="utf-8")
        self.assertIn('published: "Открыт набор"', overview)
        self.assertIn('review: "На проверке"', overview)
        self.assertNotIn("submitted:", overview)
        self.assertNotIn("approved:", overview)


if __name__ == "__main__":
    unittest.main()
