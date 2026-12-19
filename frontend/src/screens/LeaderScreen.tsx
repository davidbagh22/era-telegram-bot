import { useCallback, useEffect, useMemo, useState } from "react";
import {
  fetchLeaderActivities,
  fetchLeaderOpenTasks,
  fetchLeaderOverview,
} from "../api/client";
import { ActionCell } from "../components/ActionCell";
import { Card } from "../components/Card";
import { MetricCard } from "../components/MetricCard";
import type { LeaderOverview } from "../types/leader";
import { ActivitiesTab } from "./leader/ActivitiesTab";
import { LeaderMediaRequestPanel } from "./leader/LeaderMediaRequestPanel";
import { OpenTasksTab } from "./leader/OpenTasksTab";
import { OverviewTab } from "./leader/OverviewTab";
import { GoalsBoard } from "./leader/GoalsBoard";
import { WeeklyPulseTab } from "./leader/WeeklyPulseTab";

type LeaderSection = "overview" | "weekly-pulse" | "open-tasks" | "activities" | "media-request";

const SECTIONS: { value: LeaderSection; label: string; description: string; help: string }[] = [
  {
    value: "overview",
    label: "Моя команда",
    description: "Люди зоны: дать задачу или написать",
    help: "Список вашего контура. С карточки человека можно поставить личную задачу или открыть переписку в Telegram.",
  },
  {
    value: "open-tasks",
    label: "Задания участникам",
    description: "Открытый набор в чаты и заявки на проверке",
    help: "Это не поручение конкретному человеку, а открытое задание: объявление в чатах, заявки «Беру», принятие в команду задачи.",
  },
  {
    value: "weekly-pulse",
    label: "Пульс недели",
    description: "Короткий отчёт: факты и следующий шаг",
    help: "Раз в неделю: что уже видно системе + ваш короткий факт и следующий шаг. Не заменяет задачи.",
  },
  {
    value: "activities",
    label: "Активности",
    description: "Сдачи по событиям, где вы ответственный",
    help: "Предпроверка сдач. Баллы начисляются после финального подтверждения админом — ваше «Принять» означает, что работа ок для зоны.",
  },
];

type LoadState<T> = { status: "idle" | "loading" | "ready" | "error"; data: T | null };

function zoneLabel(overview: LeaderOverview | null): string {
  if (!overview) return "Ваша зона ответственности";
  const parts = [...overview.departments, ...overview.directions];
  if (parts.length === 0) {
    return "Зона пока не привязана к отделу или направлению — видны люди и события, доступные по вашей роли.";
  }
  return `Вы ведёте: ${parts.join(" · ")}`;
}

function metricValue(state: LoadState<unknown>, value: number): string | number {
  if (state.status === "error") return "—";
  if (state.status === "loading" && state.data == null) return "…";
  return value;
}

export function LeaderScreen({ goalsEnabled = false, onTask }: { goalsEnabled?: boolean; onTask?: (id: number) => void } = {}) {
  const [section, setSection] = useState<LeaderSection | null>(null);
  const [overviewState, setOverviewState] = useState<LoadState<LeaderOverview>>({ status: "idle", data: null });
  const [applicationsState, setApplicationsState] = useState<LoadState<number>>({ status: "idle", data: null });
  const [activitiesState, setActivitiesState] = useState<LoadState<number>>({ status: "idle", data: null });
  const [refreshKey, setRefreshKey] = useState(0);
  const [focusAssigneeId, setFocusAssigneeId] = useState<number | null>(null);

  const reloadHome = useCallback(() => setRefreshKey((key) => key + 1), []);

  useEffect(() => {
    if (section !== null) return;
    let active = true;
    setOverviewState((current) => ({ status: "loading", data: current.data }));
    setApplicationsState((current) => ({ status: "loading", data: current.data }));
    setActivitiesState((current) => ({ status: "loading", data: current.data }));

    void Promise.allSettled([
      fetchLeaderOverview(),
      fetchLeaderOpenTasks(),
      fetchLeaderActivities(),
    ]).then(([overviewResult, openTasksResult, activitiesResult]) => {
      if (!active) return;
      if (overviewResult.status === "fulfilled") {
        setOverviewState({ status: "ready", data: overviewResult.value });
      } else {
        setOverviewState((current) => ({ status: "error", data: current.data }));
      }
      if (openTasksResult.status === "fulfilled") {
        const pending = openTasksResult.value.reduce(
          (sum, task) => sum + task.applications.filter((item) => item.status === "pending").length,
          0,
        );
        setApplicationsState({ status: "ready", data: pending });
      } else {
        setApplicationsState((current) => ({ status: "error", data: current.data }));
      }
      if (activitiesResult.status === "fulfilled") {
        setActivitiesState({ status: "ready", data: activitiesResult.value.length });
      } else {
        setActivitiesState((current) => ({ status: "error", data: current.data }));
      }
    });
    return () => {
      active = false;
    };
  }, [section, refreshKey]);

  const overview = overviewState.data;
  const today = useMemo(() => {
    const pulse = overview?.today;
    return {
      inReview: pulse?.tasks_in_review ?? 0,
      overdue: pulse?.tasks_overdue ?? 0,
      eventsSoon: pulse?.events_soon ?? 0,
      teamSize: overview?.participants.length ?? 0,
      pendingApplications: applicationsState.data ?? 0,
      pendingActivities: activitiesState.data ?? 0,
    };
  }, [overview, applicationsState.data, activitiesState.data]);

  const homeFailed =
    overviewState.status === "error" ||
    applicationsState.status === "error" ||
    activitiesState.status === "error";
  const homeLoading =
    overviewState.status === "loading" ||
    applicationsState.status === "loading" ||
    activitiesState.status === "loading";

  const openSection = (next: LeaderSection, assigneeId: number | null = null) => {
    setFocusAssigneeId(assigneeId);
    setSection(next);
  };

  if (section === "media-request") {
    return <LeaderMediaRequestPanel onBack={() => setSection(null)} />;
  }

  if (section) {
    const current = SECTIONS.find((item) => item.value === section);
    return (
      <div className="era-page" style={{ padding: "1.25rem", display: "flex", flexDirection: "column", gap: "1rem" }}>
        <button type="button" onClick={() => setSection(null)} style={{ alignSelf: "flex-start" }}>
          ← К панели
        </button>
        <div>
          <p style={{ margin: "0 0 0.25rem", color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)", fontWeight: 800, textTransform: "uppercase" }}>
            Панель
          </p>
          <h1 style={{ fontFamily: "var(--era-font-display)", fontSize: "var(--era-text-2xl)", margin: 0 }}>
            {current?.label}
          </h1>
          {current?.help && (
            <p style={{ margin: "0.45rem 0 0", color: "var(--era-text-secondary)", fontSize: "0.875rem", lineHeight: 1.45 }}>
              {current.help}
            </p>
          )}
        </div>
        {section === "overview" && (
          <OverviewTab
            initialAssigneeId={focusAssigneeId}
            onAssigned={() => setFocusAssigneeId(null)}
          />
        )}
        {section === "weekly-pulse" && <WeeklyPulseTab />}
        {section === "open-tasks" && <OpenTasksTab />}
        {section === "activities" && <ActivitiesTab />}
      </div>
    );
  }

  return (
    <div className="era-page" style={{ padding: "1.25rem", display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <p style={{ margin: "0 0 0.25rem", color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)", fontWeight: 800, textTransform: "uppercase" }}>
          Рабочая панель
        </p>
        <h1 style={{ fontFamily: "var(--era-font-display)", fontSize: "var(--era-text-3xl)", margin: 0 }}>
          Панель
        </h1>
        <p style={{ margin: "0.5rem 0 0", color: "var(--era-text-muted)", lineHeight: 1.45 }}>
          {zoneLabel(overview)}. Статус лидера не даёт права управлять всей командой ЭРА — только вашей зоной и пакетами прав.
        </p>
      </div>

      {goalsEnabled && <GoalsBoard onTask={onTask} onReport={() => openSection("weekly-pulse")} />}
      <Card style={{ display: "grid", gap: "0.65rem" }}>
        <div style={{ display: "flex", justifyContent: "space-between", gap: "0.75rem", alignItems: "flex-start", flexWrap: "wrap" }}>
          <div>
            <strong style={{ fontSize: "1.05rem" }}>Сегодня</strong>
            <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-secondary)", fontSize: "0.82rem", lineHeight: 1.45 }}>
              Счётчики только по вашей зоне. Нажмите карточку, чтобы перейти к действию.
            </p>
          </div>
          {homeFailed && (
            <button type="button" onClick={reloadHome}>
              Обновить
            </button>
          )}
        </div>
        {homeFailed && (
          <p style={{ margin: 0, color: "var(--era-error)", fontSize: "0.82rem", lineHeight: 1.45 }}>
            Часть данных «Сегодня» недоступна (показано «—»). Обновите, чтобы не опираться на устаревшие или пустые нули.
          </p>
        )}
        {homeLoading && !overview && !homeFailed ? (
          <p style={{ margin: 0, color: "var(--era-text-muted)" }}>Загрузка пульса зоны…</p>
        ) : (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem" }}>
            <MetricCard
              label="На проверке"
              value={metricValue(overviewState, today.inReview)}
              tone={overviewState.status !== "error" && today.inReview > 0 ? "gold" : undefined}
              hint={overviewState.status === "error" ? "Не удалось загрузить" : "Личные задачи, которые ждут вашего решения"}
              onClick={() => openSection("overview")}
            />
            <MetricCard
              label="Заявки на задания"
              value={metricValue(applicationsState, today.pendingApplications)}
              tone={applicationsState.status !== "error" && today.pendingApplications > 0 ? "violet" : undefined}
              hint={applicationsState.status === "error" ? "Не удалось загрузить" : "Кто откликнулся на открытое задание участникам"}
              onClick={() => openSection("open-tasks")}
            />
            <MetricCard
              label="События сегодня/завтра"
              value={metricValue(overviewState, today.eventsSoon)}
              hint={overviewState.status === "error" ? "Не удалось загрузить" : "Мероприятия вашей зоны на ближайшие сутки"}
              onClick={() => openSection("overview")}
            />
            <MetricCard
              label="Активности"
              value={metricValue(activitiesState, today.pendingActivities)}
              tone={activitiesState.status !== "error" && today.pendingActivities > 0 ? "magenta" : undefined}
              hint={activitiesState.status === "error" ? "Не удалось загрузить" : "Сдачи по событиям на предпроверке"}
              onClick={() => openSection("activities")}
            />
            <MetricCard
              label="Просрочено"
              value={metricValue(overviewState, today.overdue)}
              tone={overviewState.status !== "error" && today.overdue > 0 ? "red" : undefined}
              hint={overviewState.status === "error" ? "Не удалось загрузить" : "Ваши задачи с просроченным сроком"}
              onClick={() => openSection("overview")}
            />
            <MetricCard
              label="В команде"
              value={metricValue(overviewState, today.teamSize)}
              hint={overviewState.status === "error" ? "Не удалось загрузить" : "Люди в контуре — отсюда задачи и сообщения"}
              onClick={() => openSection("overview")}
            />
          </div>
        )}
      </Card>

      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem", minWidth: 0 }}>
        {SECTIONS.map((item) => (
          <ActionCell
            key={item.value}
            title={item.label}
            description={item.description}
            onClick={() => openSection(item.value)}
          />
        ))}
        <ActionCell
          title="Медиа-запрос"
          description="Пакет (фото / рилс / полный) и срок для команды Медиа"
          onClick={() => openSection("media-request")}
        />
      </div>
    </div>
  );
}
