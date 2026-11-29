import { useRef, useState } from "react";
import { AdminBottomNav, type AdminGroup } from "../components/AdminBottomNav";
import type { AdminMetricKey } from "../types/adminMetrics";
import { AdminAllToolsScreen, ALL_ADMIN_TOOLS, type AdminToolKey } from "./admin/AdminAllToolsScreen";
import { AdminAnalyticsHubScreen } from "./admin/AdminAnalyticsHubScreen";
import { AdminApplicationsScreen } from "./admin/AdminApplicationsScreen";
import { AdminAppointLeaderScreen } from "./admin/AdminAppointLeaderScreen";
import { AdminAttendanceProofsScreen } from "./admin/AdminAttendanceProofsScreen";
import { AdminBroadcastsScreen } from "./admin/AdminBroadcastsScreen";
import { AdminCareerScreen } from "./admin/AdminCareerScreen";
import { AdminDataRightsScreen } from "./admin/AdminDataRightsScreen";
import { AdminDevelopmentScreen } from "./admin/AdminDevelopmentScreen";
import { AdminEventsScreen } from "./admin/AdminEventsScreen";
import { AdminMetricDetailScreen } from "./admin/AdminMetricDetailScreen";
import { AdminMiniAppEditorScreen } from "./admin/AdminMiniAppEditorScreen";
import { AdminOffersScreen, type OffersSection } from "./admin/AdminOffersScreen";
import { AdminOfficesScreen } from "./admin/AdminOfficesScreen";
import { AdminOverviewScreen } from "./admin/AdminOverviewScreen";
import { AdminProjectsScreen } from "./admin/AdminProjectsScreen";
import { AdminSurveysScreen } from "./admin/AdminSurveysScreen";
import { AdminTasksScreen, type TasksSection } from "./admin/AdminTasksScreen";
import { AdminToolsScreen, type ToolsSection } from "./admin/AdminToolsScreen";
import { AdminUsersScreen } from "./admin/AdminUsersScreen";
import { AdminVerificationScreen } from "./admin/AdminVerificationScreen";
import { AdminWorkcenterScreen } from "./admin/AdminWorkcenterScreen";

type EventsLaunch = { section: "moderation" | "activities" | "operations" | "create"; activitiesMode?: "review" | "manage" };
type ProjectsLaunch = { section: "create" | "moderation" | "team-posts" };
type TasksLaunch = { section: TasksSection; openCreate?: boolean };
type ToolsLaunch = { section: ToolsSection };
type MetricDetail = { metric: AdminMetricKey; total: number };

type InitialAdminRoute = {
  tab: AdminGroup;
  activeTool: AdminToolKey | null;
  showAllTools: boolean;
  toolsLaunch: ToolsLaunch | null;
  tasksLaunch: TasksLaunch | null;
  eventsLaunch: EventsLaunch | null;
  overviewView: "home" | "decisions";
  applicationId: number | null;
};

function positiveId(value: string | null): number | null {
  if (!value) return null;
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
}

function initialAdminRoute(): InitialAdminRoute {
  const query = new URLSearchParams(window.location.search);
  const section = query.get("adminSection");
  const base: InitialAdminRoute = {
    tab: "home",
    activeTool: null,
    showAllTools: false,
    toolsLaunch: null,
    tasksLaunch: null,
    eventsLaunch: null,
    overviewView: "home",
    applicationId: null,
  };
  if (section === "applications") return { ...base, activeTool: "applications", applicationId: positiveId(query.get("applicationId")) };
  if (section === "team-tasks") return { ...base, tab: "tasks", tasksLaunch: { section: "leaders" } };
  if (section === "offices") return { ...base, activeTool: "offices" };
  if (section === "appoint-leader") return { ...base, activeTool: "appoint-leader" };
  if (section === "events") return { ...base, tab: "events" };
  if (section === "create-event") return { ...base, tab: "events", eventsLaunch: { section: "create" } };
  if (section === "tasks") return { ...base, tab: "tasks" };
  if (section === "create-task") return { ...base, tab: "tasks", tasksLaunch: { section: "create", openCreate: true } };
  if (section === "broadcast") return { ...base, tab: "broadcasts" };
  if (section === "decisions") return { ...base, tab: "home", overviewView: "decisions" };
  if (section === "analytics") return { ...base, tab: "analytics" };
  return base;
}

function ToolHeader({ title, onBack }: { title: string; onBack: () => void }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      <button type="button" onClick={onBack} style={{ alignSelf: "flex-start" }}>
        ← Назад
      </button>
      <h1 style={{ margin: 0, fontSize: "var(--era-text-2xl)" }}>{title}</h1>
    </div>
  );
}

export function AdminScreen() {
  const [launchRoute] = useState<InitialAdminRoute>(() => initialAdminRoute());
  const [group, setGroup] = useState<AdminGroup>(launchRoute.tab);
  const [showAllTools, setShowAllTools] = useState<boolean>(launchRoute.showAllTools);
  const [activeTool, setActiveTool] = useState<AdminToolKey | null>(launchRoute.activeTool);
  const [offersInitialSection, setOffersInitialSection] = useState<OffersSection>("applications");
  const [eventsLaunch, setEventsLaunch] = useState<EventsLaunch | null>(launchRoute.eventsLaunch);
  const [projectsLaunch, setProjectsLaunch] = useState<ProjectsLaunch | null>(null);
  const [tasksLaunch, setTasksLaunch] = useState<TasksLaunch | null>(launchRoute.tasksLaunch);
  const [toolsLaunch, setToolsLaunch] = useState<ToolsLaunch | null>(launchRoute.toolsLaunch);
  const [metricDetail, setMetricDetail] = useState<MetricDetail | null>(null);
  const [broadcastEventTarget, setBroadcastEventTarget] = useState<{ id: number; title: string } | null>(null);
  const [eventsLaunchSeq, setEventsLaunchSeq] = useState(0);
  const [tasksLaunchSeq, setTasksLaunchSeq] = useState(0);

  // Preserve scroll position across the 5 permanent tabs.
  const scrollByTab = useRef<Record<AdminGroup, number>>({
    home: 0,
    broadcasts: 0,
    events: 0,
    tasks: 0,
    analytics: 0,
  });

  const changeGroup = (next: AdminGroup) => {
    scrollByTab.current[group] = window.scrollY;
    setGroup(next);
    if (next === "home") {
      setShowAllTools(false);
      setActiveTool(null);
      setMetricDetail(null);
    }
    window.requestAnimationFrame(() => {
      window.scrollTo(0, scrollByTab.current[next] ?? 0);
    });
  };

  const openTool = (tool: AdminToolKey, extra?: { offers?: OffersSection; projects?: ProjectsLaunch | null; tools?: ToolsLaunch | null }) => {
    scrollByTab.current[group] = window.scrollY;
    setGroup("home");
    setShowAllTools(false);
    setMetricDetail(null);
    setActiveTool(tool);
    if (extra?.offers) setOffersInitialSection(extra.offers);
    if (extra?.projects !== undefined) setProjectsLaunch(extra.projects);
    if (extra?.tools !== undefined) setToolsLaunch(extra.tools);
    window.scrollTo(0, 0);
  };

  const openEvents = (launch: EventsLaunch | null = null) => {
    setEventsLaunch(launch);
    setEventsLaunchSeq((n) => n + 1);
    changeGroup("events");
  };

  const openTasks = (launch: TasksLaunch | null = null) => {
    setTasksLaunch(launch);
    setTasksLaunchSeq((n) => n + 1);
    changeGroup("tasks");
  };

  const openBroadcasts = (eventTarget?: { id: number; title: string } | null) => {
    if (eventTarget !== undefined) setBroadcastEventTarget(eventTarget);
    changeGroup("broadcasts");
  };

  const openMetric = (metric: AdminMetricKey, total: number) => {
    setGroup("home");
    setActiveTool(null);
    setShowAllTools(false);
    setMetricDetail({ metric, total });
  };

  const openMetricEntity = (entityType: string) => {
    if (entityType === "user") openTool("participants");
    else if (entityType === "project") openTool("projects");
    else if (entityType === "event" || entityType === "event_registration") openEvents();
    else if (entityType === "task_submission") openTasks({ section: "review" });
  };

  const activeToolMeta = activeTool ? ALL_ADMIN_TOOLS.find((t) => t.key === activeTool) : null;

  return (
    <div className="era-page" style={{ minHeight: "100vh", display: "flex", flexDirection: "column", minWidth: 0 }}>
      <div
        data-admin-content
        style={{
          flex: "1 1 auto",
          minWidth: 0,
          padding:
            "1.1rem 1rem calc(var(--era-admin-nav-height, 3.75rem) + 0.55rem + var(--era-safe-bottom) + 1.5rem)",
          display: "flex",
          flexDirection: "column",
          gap: "1rem",
        }}
      >
        {group === "home" && (
          metricDetail ? (
            <AdminMetricDetailScreen
              metric={metricDetail.metric}
              expectedTotal={metricDetail.total}
              onBack={() => setMetricDetail(null)}
              onOpenEntity={openMetricEntity}
            />
          ) : activeTool === "miniapp-editor" ? (
            <AdminMiniAppEditorScreen
              onBack={() => setActiveTool(null)}
              onOpenEntity={(entity) => {
                if (entity === "events") openEvents({ section: "operations" });
                else if (entity === "tasks") openTasks({ section: "leaders" });
                else if (entity === "projects") openTool("projects");
                else if (entity === "certificates") openTool("career");
                else openTool("participants");
              }}
            />
          ) : activeTool ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
              <ToolHeader
                title={activeToolMeta?.label ?? "Инструмент"}
                onBack={() => {
                  setActiveTool(null);
                  setShowAllTools(true);
                }}
              />
              {activeTool === "participants" && <AdminUsersScreen />}
              {activeTool === "applications" && <AdminApplicationsScreen initialApplicationId={launchRoute.applicationId} />}
              {activeTool === "verification" && <AdminVerificationScreen />}
              {activeTool === "development" && <AdminDevelopmentScreen />}
              {activeTool === "career" && <AdminCareerScreen />}
              {activeTool === "leaders-chat" && <AdminWorkcenterScreen />}
              {activeTool === "appoint-leader" && <AdminAppointLeaderScreen />}
              {activeTool === "offices" && <AdminOfficesScreen />}
              {activeTool === "data-rights" && <AdminDataRightsScreen />}
              {activeTool === "projects" && (
                <AdminProjectsScreen key={projectsLaunch?.section ?? "menu"} initialSection={projectsLaunch?.section ?? null} />
              )}
              {activeTool === "offers" && <AdminOffersScreen key={offersInitialSection} initialSection={offersInitialSection} />}
              {activeTool === "surveys" && <AdminSurveysScreen />}
              {activeTool === "attendance-proofs" && <AdminAttendanceProofsScreen />}
              {activeTool === "comms-tools" && (
                <AdminToolsScreen key={toolsLaunch?.section ?? "menu"} initialSection={toolsLaunch?.section ?? null} />
              )}
            </div>
          ) : showAllTools ? (
            <AdminAllToolsScreen
              onBack={() => setShowAllTools(false)}
              onSelect={(toolKey) => openTool(toolKey)}
            />
          ) : (
            <AdminOverviewScreen
              onOpenPeople={() => openTool("participants")}
              onOpenApplications={() => openTool("applications")}
              onOpenVerification={() => openTool("verification")}
              onOpenCareer={() => openTool("career")}
              onOpenProjects={() => openTool("projects")}
              onOpenProjectReview={() => openTool("projects", { projects: { section: "moderation" } })}
              onOpenEvents={() => openEvents()}
              onOpenEventCreate={() => openEvents({ section: "create" })}
              onOpenEventModeration={() => openEvents({ section: "moderation" })}
              onOpenEventWaitlist={() => openEvents({ section: "operations" })}
              onOpenActivityResults={() => openEvents({ section: "activities", activitiesMode: "review" })}
              onOpenAttendanceProofs={() => openTool("attendance-proofs")}
              onOpenTasks={() => openTasks()}
              onOpenTaskCreate={() => openTasks({ section: "create", openCreate: true })}
              onOpenTaskReview={() => openTasks({ section: "review" })}
              onOpenOffers={() => openTool("offers", { offers: "rewards" })}
              onOpenBroadcast={() => openBroadcasts(null)}
              onOpenComms={() => openTool("comms-tools")}
              onOpenAnalytics={() => changeGroup("analytics")}
              onOpenMiniAppEditor={() => openTool("miniapp-editor")}
              onOpenAllTools={() => {
                setActiveTool(null);
                setMetricDetail(null);
                setShowAllTools(true);
              }}
              onOpenMetric={openMetric}
              initialView={launchRoute.overviewView}
            />
          )
        )}

        {group === "broadcasts" && (
          <AdminBroadcastsScreen
            initialEventId={broadcastEventTarget?.id ?? null}
            initialEventTitle={broadcastEventTarget?.title ?? null}
            onClearEventTarget={() => setBroadcastEventTarget(null)}
          />
        )}

        {group === "events" && (
          <AdminEventsScreen
            key={`${eventsLaunchSeq}:${eventsLaunch?.section ?? "menu"}:${eventsLaunch?.activitiesMode ?? ""}`}
            initialSection={eventsLaunch?.section ?? null}
            initialActivitiesMode={eventsLaunch?.activitiesMode ?? null}
            onMessageRegistrants={(id, title) => openBroadcasts({ id, title })}
          />
        )}

        {group === "tasks" && (
          <AdminTasksScreen
            key={`${tasksLaunchSeq}:${tasksLaunch?.section ?? "menu"}:${tasksLaunch?.openCreate ? "open" : "closed"}`}
            initialSection={tasksLaunch?.section ?? null}
            initialOpenCreate={Boolean(tasksLaunch?.openCreate)}
          />
        )}

        {group === "analytics" && (
          <AdminAnalyticsHubScreen
            onAction={(action) => {
              if (action === "people") openTool("participants");
              else if (action === "applications") openTool("applications");
              else if (action === "events") openEvents();
              else if (action === "projects") openTool("projects");
              else if (action === "tasks") openTasks();
              else if (action === "offers") openTool("offers", { offers: "rewards" });
            }}
          />
        )}
      </div>
      <AdminBottomNav active={group} onChange={changeGroup} />
    </div>
  );
}
