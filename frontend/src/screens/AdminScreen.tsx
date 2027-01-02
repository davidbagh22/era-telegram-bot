import { useCallback, useEffect, useRef, useState } from "react";
import { fetchAdminDashboard } from "../api/client";
import { AdminBottomNav, type AdminGroup } from "../components/AdminBottomNav";
import { AdminBackButton, AdminSectionHeader } from "../components/AdminSection";
import { useAsync, type AsyncState } from "../hooks/useAsync";
import type { DashboardData } from "../types/admin";
import type { AdminMetricKey } from "../types/adminMetrics";
import { AdminAllToolsScreen, ALL_ADMIN_TOOLS, type AdminSectionName, type AdminToolKey } from "./admin/AdminAllToolsScreen";
import { GoalsBoard } from "./leader/GoalsBoard";
import { LeaderSpace } from "./leader/LeaderSpace";
import { AdminAnalyticsHome } from "./admin/AdminAnalyticsHome";
import type { AnalyticsHubAction } from "./admin/AdminAnalyticsHubScreen";
import { AdminApplicationsScreen } from "./admin/AdminApplicationsScreen";
import { AdminTeamRightsScreen } from "./admin/AdminTeamRightsScreen";
import { AdminAttendanceProofsScreen } from "./admin/AdminAttendanceProofsScreen";
import { openNativeQueue, type AttentionKey } from "./admin/AdminAttentionCard";
import { AdminBroadcastsScreen, type BroadcastsTool } from "./admin/AdminBroadcastsScreen";
import { AdminCareerScreen } from "./admin/AdminCareerScreen";
import { AdminDataRightsScreen } from "./admin/AdminDataRightsScreen";
import { AdminDecisionQueueScreen } from "./admin/AdminDecisionQueueScreen";
import { AdminDevelopmentScreen } from "./admin/AdminDevelopmentScreen";
import { AdminEventsScreen } from "./admin/AdminEventsScreen";
import { AdminMetricDetailScreen } from "./admin/AdminMetricDetailScreen";
import { AdminMiniAppEditorScreen } from "./admin/AdminMiniAppEditorScreen";
import { AdminOffersScreen, type OffersSection } from "./admin/AdminOffersScreen";
import { AdminOfficesScreen } from "./admin/AdminOfficesScreen";
import { AdminPeopleHub } from "./admin/AdminPeopleHub";
import { AdminTeamHub } from "./admin/AdminTeamHub";
import { AdminProjectsScreen } from "./admin/AdminProjectsScreen";
import { AdminSurveysScreen } from "./admin/AdminSurveysScreen";
import { AdminTasksScreen, type TasksSection } from "./admin/AdminTasksScreen";
import { AdminToolsScreen, type ToolsSection } from "./admin/AdminToolsScreen";
import { AdminUsersScreen } from "./admin/AdminUsersScreen";
import { AdminVerificationScreen } from "./admin/AdminVerificationScreen";
import { AdminWorkcenterScreen } from "./admin/AdminWorkcenterScreen";

type EventsSection = "moderation" | "activities" | "operations" | "create";
type EventsLaunch = { section: EventsSection; activitiesMode?: "review" | "manage" };
type ProjectsLaunch = { section: "create" | "moderation" | "team-posts" };
type BroadcastsLaunch = { view: "compose" | "history" | null; eventTarget: { id: number; title: string } | null };
type AnalyticsView = { kind: "home" } | { kind: "decisions" } | { kind: "all-tools" } | { kind: "metric"; metric: AdminMetricKey; total: number };

const SECTION_TAB: Record<AdminSectionName, AdminGroup> = {
  Аналитика: "analytics",
  События: "events",
  Рассылки: "broadcasts",
  Люди: "people",
  Команда: "team",
};

const TAB_BACK_LABEL: Record<AdminGroup, string> = {
  analytics: "К аналитике",
  events: "К событиям",
  broadcasts: "К рассылкам",
  people: "К людям",
  team: "К команде",
};

const TOOL_TAB = Object.fromEntries(ALL_ADMIN_TOOLS.map((tool) => [tool.key, SECTION_TAB[tool.group]])) as Record<AdminToolKey, AdminGroup>;

const TASK_TOOLS: Partial<Record<AdminToolKey, TasksSection | null>> = {
  tasks: null,
  "tasks-leaders": "leaders",
  "tasks-create": "create",
  "tasks-review": "review",
  "tasks-missions": "missions",
};

const COMMS_TOOLS: Partial<Record<AdminToolKey, ToolsSection>> = {
  "team-structure": "structure",
  "team-goals": "goals",
  "team-contacts": "contacts",
  "comms-chats": "chats",
  "comms-greetings": "greetings",
  "comms-channel": "channel",
  "comms-autocontent": "autocontent",
};

const EVENT_TOOLS: Partial<Record<AdminToolKey, EventsSection>> = {
  "events-create": "create",
  "events-operations": "operations",
  "events-moderation": "moderation",
  "events-activities": "activities",
};

type EmptyTools = Record<AdminGroup, AdminToolKey | null>;
const NO_TOOLS: EmptyTools = { analytics: null, events: null, broadcasts: null, people: null, team: null };

type InitialAdminRoute = {
  tab: AdminGroup;
  tool: AdminToolKey | null;
  tasksOpenCreate: boolean;
  eventsLaunch: EventsLaunch | null;
  broadcastsView: BroadcastsLaunch["view"];
  analyticsView: AnalyticsView;
  applicationId: number | null;
};

function positiveId(value: string | null): number | null {
  if (!value) return null;
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
}

/** Old `adminSection` deep links (bot buttons, notifications) keep landing on the same function. */
function initialAdminRoute(): InitialAdminRoute {
  const query = new URLSearchParams(window.location.search);
  const section = query.get("adminSection");
  const base: InitialAdminRoute = {
    tab: "analytics",
    tool: null,
    tasksOpenCreate: false,
    eventsLaunch: null,
    broadcastsView: null,
    analyticsView: { kind: "home" },
    applicationId: null,
  };
  if (section === "applications") return { ...base, tab: "people", tool: "applications", applicationId: positiveId(query.get("applicationId")) };
  if (section === "team-tasks") return { ...base, tab: "team", tool: "tasks-leaders" };
  if (section === "offices") return { ...base, tab: "team", tool: "offices" };
  if (section === "appoint-leader") return { ...base, tab: "team", tool: "appoint-leader" };
  if (section === "people") return { ...base, tab: "people" };
  if (section === "tasks" || section === "team") return { ...base, tab: "team" };
  if (section === "create-task") return { ...base, tab: "team", tool: "tasks-create", tasksOpenCreate: true };
  if (section === "events") return { ...base, tab: "events" };
  if (section === "create-event") return { ...base, tab: "events", eventsLaunch: { section: "create" } };
  if (section === "broadcast") return { ...base, tab: "broadcasts", broadcastsView: "compose" };
  if (section === "decisions") return { ...base, analyticsView: { kind: "decisions" } };
  if (section === "broadcast-history") return { ...base, tab: "broadcasts", broadcastsView: "history" };
  // Any other tool opens by its own key, so a bot button never stops at the first screen.
  const tool = ALL_ADMIN_TOOLS.find((item) => item.key === section)?.key;
  const eventSection = tool && EVENT_TOOLS[tool];
  if (eventSection) return { ...base, tab: "events", eventsLaunch: { section: eventSection, activitiesMode: eventSection === "activities" ? "review" : undefined } };
  if (tool) return { ...base, tab: TOOL_TAB[tool], tool };
  return base;
}

export function AdminScreen({ goalsEnabled = false, onTask, space = null }: {
  goalsEnabled?: boolean; onTask?: (id: number) => void; space?: number | "new" | "home" | null;
} = {}) {
  const [start, setStart] = useState(space === "home" ? null : space);
  const started = useCallback(() => setStart(null), []);
  const [launchRoute] = useState<InitialAdminRoute>(() => (space ? { ...initialAdminRoute(), tab: "team", tool: null } : initialAdminRoute()));
  const [group, setGroup] = useState<AdminGroup>(launchRoute.tab);
  const [toolByTab, setToolByTab] = useState<EmptyTools>(() => (
    launchRoute.tool ? { ...NO_TOOLS, [TOOL_TAB[launchRoute.tool]]: launchRoute.tool } : NO_TOOLS
  ));
  const [analyticsView, setAnalyticsView] = useState<AnalyticsView>(launchRoute.analyticsView);
  const [tasksOpenCreate, setTasksOpenCreate] = useState(launchRoute.tasksOpenCreate);
  const [offersSection, setOffersSection] = useState<OffersSection>("applications");
  const [projectsLaunch, setProjectsLaunch] = useState<ProjectsLaunch | null>(null);
  const [eventsLaunch, setEventsLaunch] = useState<EventsLaunch | null>(launchRoute.eventsLaunch);
  const [eventsSeq, setEventsSeq] = useState(0);
  const [broadcastsLaunch, setBroadcastsLaunch] = useState<BroadcastsLaunch>({ view: launchRoute.broadcastsView, eventTarget: null });
  const [broadcastsSeq, setBroadcastsSeq] = useState(0);
  const [attendanceProofEventId, setAttendanceProofEventId] = useState<number | null>(null);
  const [dashboardKey, setDashboardKey] = useState(0);
  const dashboardRequest = useAsync(() => fetchAdminDashboard(), [dashboardKey]);
  const lastDashboard = useRef<DashboardData | null>(null);
  if (dashboardRequest.status === "ready") lastDashboard.current = dashboardRequest.data;
  // Keep the previous counts on screen while a refresh is in flight.
  const dashboard: AsyncState<DashboardData> =
    dashboardRequest.status === "loading" && lastDashboard.current
      ? { status: "ready", data: lastDashboard.current }
      : dashboardRequest;
  const pendingApplications = dashboard.status === "ready" ? (dashboard.data.metrics.users_pending ?? null) : null;

  const scrollByTab = useRef<Record<AdminGroup, number>>({ analytics: 0, events: 0, broadcasts: 0, people: 0, team: 0 });

  const showTab = (next: AdminGroup, resetScroll = false) => {
    scrollByTab.current[group] = window.scrollY;
    setGroup(next);
    window.requestAnimationFrame(() => window.scrollTo(0, resetScroll ? 0 : scrollByTab.current[next] ?? 0));
  };

  const setTool = (tab: AdminGroup, tool: AdminToolKey | null) => setToolByTab((current) => ({ ...current, [tab]: tool }));

  const returnToHub = (tab: AdminGroup) => {
    setTool(tab, null);
    if (tab === "analytics") setAnalyticsView({ kind: "home" });
    if (tab === "events") {
      setEventsLaunch(null);
      setEventsSeq((n) => n + 1);
      setAttendanceProofEventId(null);
    }
    if (tab === "broadcasts") {
      setBroadcastsLaunch({ view: null, eventTarget: null });
      setBroadcastsSeq((n) => n + 1);
    }
    window.scrollTo(0, 0);
  };

  const openEvents = (launch: EventsLaunch | null = null) => {
    setTool("events", null);
    setEventsLaunch(launch);
    setEventsSeq((n) => n + 1);
    showTab("events", true);
  };

  const openBroadcasts = (view: BroadcastsLaunch["view"], eventTarget: BroadcastsLaunch["eventTarget"] = null) => {
    setTool("broadcasts", null);
    setBroadcastsLaunch({ view, eventTarget });
    setBroadcastsSeq((n) => n + 1);
    showTab("broadcasts", true);
  };

  const openTool = (tool: AdminToolKey, extra?: { offers?: OffersSection; projects?: ProjectsLaunch | null; openCreate?: boolean }) => {
    const eventSection = EVENT_TOOLS[tool];
    if (eventSection) return openEvents({ section: eventSection });
    if (tool === "broadcast-compose") return openBroadcasts("compose");
    if (tool === "broadcast-history") return openBroadcasts("history");
    // General queue entries (Все инструменты, etc.) must not keep a prior event filter.
    if (tool === "attendance-proofs") setAttendanceProofEventId(null);
    const tab = TOOL_TAB[tool];
    if (extra?.offers) setOffersSection(extra.offers);
    if (extra?.projects !== undefined) setProjectsLaunch(extra.projects);
    setTasksOpenCreate(Boolean(extra?.openCreate));
    if (tab === "analytics") setAnalyticsView({ kind: "home" });
    setTool(tab, tool);
    showTab(tab, true);
  };

  /** Event-card path may keep eventId; omit it for the global photo queue. */
  const openAttendanceProofs = (eventId?: number) => {
    setAttendanceProofEventId(eventId ?? null);
    const tab = TOOL_TAB["attendance-proofs"];
    setTool(tab, "attendance-proofs");
    showTab(tab, true);
  };

  const changeGroup = (next: AdminGroup) => {
    if (next === group) returnToHub(next);
    else showTab(next);
  };

  const resolveAttention = (key: AttentionKey) => {
    if (key === "users_pending") openTool("applications");
    else if (key === "events_pending") openEvents({ section: "moderation" });
    else if (key === "projects_review") openTool("projects", { projects: { section: "moderation" } });
    else if (key === "attendance_proofs") openAttendanceProofs();
    else if (key === "activity_results") openEvents({ section: "activities", activitiesMode: "review" });
    else if (key === "tasks_attention") setAnalyticsView({ kind: "decisions" });
    else if (key === "questions") openNativeQueue("admin_question_attention");
    else if (key === "rewards") openTool("offers", { offers: "rewards" });
    else if (key === "portfolio") openTool("career");
    else if (key === "event_waitlist") openEvents({ section: "operations" });
  };

  const openHubAction = (action: AnalyticsHubAction) => {
    if (action === "people") openTool("participants");
    else if (action === "applications") openTool("applications");
    else if (action === "events") openEvents();
    else if (action === "projects") openTool("projects");
    else if (action === "tasks") openTool("tasks-leaders");
    else if (action === "offers") openTool("offers", { offers: "rewards" });
  };

  const openMetricEntity = (entityType: string) => {
    if (entityType === "user") openTool("participants");
    else if (entityType === "project") openTool("projects");
    else if (entityType === "event" || entityType === "event_registration") openEvents({ section: "operations" });
    else if (entityType === "task_submission") openTool("tasks-review");
  };

  const renderTool = (tab: AdminGroup, tool: AdminToolKey) => {
    const back = () => returnToHub(tab);
    const backLabel = TAB_BACK_LABEL[tab];
    const taskSection = TASK_TOOLS[tool];
    if (taskSection !== undefined) {
      return (
        <AdminTasksScreen
          key={`${tool}:${tasksOpenCreate ? "open" : "closed"}`}
          initialSection={taskSection}
          initialOpenCreate={tasksOpenCreate}
          onExit={back}
          exitLabel={backLabel}
        />
      );
    }
    const commsSection = COMMS_TOOLS[tool];
    if (commsSection) return <AdminToolsScreen key={tool} initialSection={commsSection} onExit={back} exitLabel={backLabel} />;
    if (tool === "miniapp-editor") {
      return (
        <AdminMiniAppEditorScreen
          onBack={back}
          onOpenEntity={(entity) => {
            if (entity === "events") openEvents({ section: "operations" });
            else if (entity === "tasks") openTool("tasks-leaders");
            else if (entity === "projects") openTool("projects");
            else if (entity === "certificates") openTool("career");
            else openTool("participants");
          }}
        />
      );
    }
    if (tool === "appoint-leader") {
      return <AdminTeamRightsScreen onExit={back} />;
    }
    const meta = ALL_ADMIN_TOOLS.find((item) => item.key === tool);
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "1rem", minWidth: 0 }}>
        <AdminBackButton label={backLabel} onClick={back} />
        <AdminSectionHeader title={meta?.label ?? "Инструмент"} />
        {tool === "participants" && <AdminUsersScreen />}
        {tool === "applications" && <AdminApplicationsScreen initialApplicationId={launchRoute.applicationId} />}
        {tool === "verification" && <AdminVerificationScreen />}
        {tool === "development" && <AdminDevelopmentScreen />}
        {tool === "data-rights" && <AdminDataRightsScreen />}
        {tool === "leaders-chat" && <AdminWorkcenterScreen />}
        {tool === "offices" && <AdminOfficesScreen />}
        {tool === "projects" && <AdminProjectsScreen key={projectsLaunch?.section ?? "menu"} initialSection={projectsLaunch?.section ?? null} />}
        {tool === "offers" && <AdminOffersScreen key={offersSection} initialSection={offersSection} />}
        {tool === "career" && <AdminCareerScreen />}
        {tool === "attendance-proofs" && <AdminAttendanceProofsScreen eventId={attendanceProofEventId} />}
        {tool === "surveys" && <AdminSurveysScreen />}
      </div>
    );
  };

  const activeTool = toolByTab[group];

  // Resolver screens change the counts shown on these hubs; refetch whenever one comes back into view.
  const metricsHub = !activeTool && ((group === "analytics" && analyticsView.kind === "home") || group === "people") ? group : null;
  const previousMetricsHub = useRef(metricsHub);
  useEffect(() => {
    if (metricsHub && metricsHub !== previousMetricsHub.current) setDashboardKey((value) => value + 1);
    previousMetricsHub.current = metricsHub;
  }, [metricsHub]);

  return (
    <div className="era-page" style={{ minHeight: "100vh", display: "flex", flexDirection: "column", minWidth: 0 }}>
      <div className="era-admin-content" data-admin-content data-admin-section={group}>
        {activeTool ? renderTool(group, activeTool) : (
          <>
            {goalsEnabled && group === "analytics" && analyticsView.kind === "home" && <GoalsBoard onTask={onTask} />}
            {group === "analytics" && (
              analyticsView.kind === "decisions" ? (
                <AdminDecisionQueueScreen
                  onBack={() => setAnalyticsView({ kind: "home" })}
                  onOpenTaskReview={() => openTool("tasks-review")}
                  onOpenNativeTaskQueue={() => openNativeQueue("admin_task_attention")}
                  onChanged={() => setDashboardKey((value) => value + 1)}
                />
              ) : analyticsView.kind === "all-tools" ? (
                <AdminAllToolsScreen onBack={() => setAnalyticsView({ kind: "home" })} onSelect={(key) => openTool(key)} />
              ) : analyticsView.kind === "metric" ? (
                <AdminMetricDetailScreen
                  metric={analyticsView.metric}
                  expectedTotal={analyticsView.total}
                  onBack={() => setAnalyticsView({ kind: "home" })}
                  onOpenEntity={openMetricEntity}
                />
              ) : (
                <AdminAnalyticsHome
                  dashboard={dashboard}
                  onResolve={resolveAttention}
                  onOpenDecisions={() => setAnalyticsView({ kind: "decisions" })}
                  onOpenMetric={(metric, total) => setAnalyticsView({ kind: "metric", metric, total })}
                  onOpenApplications={() => openTool("applications")}
                  onAction={openHubAction}
                  onOpenMiniAppEditor={() => openTool("miniapp-editor")}
                  onOpenAllTools={() => setAnalyticsView({ kind: "all-tools" })}
                />
              )
            )}

            {group === "events" && (
              <AdminEventsScreen
                key={`${eventsSeq}:${eventsLaunch?.section ?? "menu"}:${eventsLaunch?.activitiesMode ?? ""}`}
                initialSection={eventsLaunch?.section ?? null}
                initialActivitiesMode={eventsLaunch?.activitiesMode ?? null}
                onMessageRegistrants={(id, title) => openBroadcasts("compose", { id, title })}
                onOpenAttendanceProofs={openAttendanceProofs}
                onOpenPortfolio={() => openTool("career")}
              />
            )}

            {group === "broadcasts" && (
              <AdminBroadcastsScreen
                key={broadcastsSeq}
                initialView={broadcastsLaunch.view}
                initialEventId={broadcastsLaunch.eventTarget?.id ?? null}
                initialEventTitle={broadcastsLaunch.eventTarget?.title ?? null}
                onClearEventTarget={() => setBroadcastsLaunch((current) => ({ ...current, eventTarget: null }))}
                onOpenTool={(tool: BroadcastsTool) => openTool(tool)}
              />
            )}

            {group === "people" && (
              <AdminPeopleHub pendingApplications={pendingApplications} onOpen={(key) => openTool(key)} />
            )}

            {group === "team" && (
              <AdminTeamHub
                space={goalsEnabled ? (fallback, more) => (
                  <LeaderSpace onTask={onTask} start={start} onStarted={started} onAppoint={() => openTool("offices")} fallback={fallback} more={more} />
                ) : undefined}
                onOpen={(key) => openTool(key)}
                onCreateLeaderTask={() => openTool("tasks-leaders", { openCreate: true })}
                onCreateParticipantTask={() => openTool("tasks-create", { openCreate: true })}
              />
            )}
          </>
        )}
      </div>
      <AdminBottomNav active={group} onChange={changeGroup} />
    </div>
  );
}
