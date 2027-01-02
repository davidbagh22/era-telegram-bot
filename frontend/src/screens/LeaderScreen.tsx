import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import {
  fetchLeaderActivities,
  fetchLeaderOpenTasks,
  fetchLeaderOverview,
} from "../api/client";
import { ActionCell } from "../components/ActionCell";
import { Card } from "../components/Card";
import type { LeaderOverview } from "../types/leader";
import { ActivitiesTab } from "./leader/ActivitiesTab";
import { LeaderMediaRequestPanel } from "./leader/LeaderMediaRequestPanel";
import { OpenTasksTab } from "./leader/OpenTasksTab";
import { OverviewTab } from "./leader/OverviewTab";
import { GoalsBoard } from "./leader/GoalsBoard";
import { LeaderSpace } from "./leader/LeaderSpace";
import "./panels.css";
import { WeeklyPulseTab } from "./leader/WeeklyPulseTab";

type LeaderSection = "overview" | "weekly-pulse" | "open-tasks" | "activities" | "media-request" | "goals";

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
    return "Зона пока не привязана к отделу — видны люди и события по вашей роли.";
  }
  return `Вы ведёте: ${parts.join(" · ")}`;
}

function metricValue(state: LoadState<unknown>, value: number): string | number {
  if (state.status === "error") return "—";
  if (state.status === "loading" && state.data == null) return "…";
  return value;
}

export function LeaderScreen({ goalsEnabled = false, onTask, space = null }: {
  goalsEnabled?: boolean; onTask?: (id: number) => void; space?: number | "new" | "home" | null;
} = {}) {
  const [start, setStart] = useState(space === "home" ? null : space);
  const started = useCallback(() => setStart(null), []);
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

  if (section === "goals") {
    return (
      <div className="era-page" style={{ padding: "1.25rem", display: "flex", flexDirection: "column", gap: "1rem" }}>
        <button type="button" onClick={() => setSection(null)} style={{ alignSelf: "flex-start" }}>← К панели</button>
        <GoalsBoard standalone onTask={onTask} onReport={() => openSection("weekly-pulse")} />
      </div>
    );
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

  // Home (2026-12): one clear action, then only what needs attention now.
  const metricsReady = !homeLoading || overview !== null;
  const todo: { key: string; title: string; description: string; count: number; open: LeaderSection }[] = [
    { key: "review", title: "Проверить результаты", description: "Личные задачи ждут вашего решения", count: today.inReview, open: "overview" },
    { key: "overdue", title: "Просроченные задачи", description: "Срок прошёл — уточните статус или перенесите", count: today.overdue, open: "overview" },
    { key: "applications", title: "Заявки на задания", description: "Участники откликнулись на открытое задание", count: today.pendingApplications, open: "open-tasks" },
    { key: "activities", title: "Сдачи по событиям", description: "Предпроверка перед начислением баллов", count: today.pendingActivities, open: "activities" },
  ].filter((item) => item.count > 0) as { key: string; title: string; description: string; count: number; open: LeaderSection }[];

  // People without a 2027 appointment keep the ordinary panel header.
  const classic = (
    <>
      <div>
        <p style={{ margin: "0 0 0.25rem", color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)", fontWeight: 800, textTransform: "uppercase" }}>
          Моя зона
        </p>
        <h1 style={{ fontFamily: "var(--era-font-display)", fontSize: "var(--era-text-3xl)", margin: 0 }}>
          Панель
        </h1>
        <p style={{ margin: "0.5rem 0 0", color: "var(--era-text-muted)", lineHeight: 1.45 }}>
          {zoneLabel(overview)}
        </p>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1.2fr 1fr", gap: "0.6rem" }}>
        <button
          type="button"
          aria-label="＋ Дать задачу"
          onClick={() => openSection("overview")}
          style={{
            minHeight: 132,
            border: 0,
            borderRadius: "var(--era-radius-card)",
            padding: "1rem",
            background: "linear-gradient(150deg, color-mix(in srgb, var(--era-primary) 75%, #ffffff), var(--era-primary) 60%, color-mix(in srgb, var(--era-primary) 70%, #000000))",
            color: "#ffffff",
            boxShadow: "var(--era-shadow-red)",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            alignItems: "flex-start",
            textAlign: "left",
          }}
        >
          <span aria-hidden="true" style={{ width: 40, height: 40, borderRadius: 14, background: "rgba(255,255,255,.22)", display: "grid", placeItems: "center", fontSize: "1.4rem", fontWeight: 700 }}>＋</span>
          <span style={{ fontFamily: "var(--era-font-display)", fontWeight: 700, fontSize: "1.05rem", lineHeight: 1.2 }}>Дать задачу</span>
        </button>
        <div style={{ display: "grid", gap: "0.6rem" }}>
          <Card white onClick={() => openSection("overview")} style={{ padding: "0.75rem 0.9rem" }}>
            <strong style={{ display: "block", fontFamily: "var(--era-font-display)", fontSize: "1.35rem" }}>{metricValue(overviewState, today.teamSize)}</strong>
            <span style={{ fontSize: "0.78rem", color: "var(--era-text-secondary)" }}>в команде</span>
          </Card>
          <Card onClick={() => openSection("overview")} style={{ padding: "0.75rem 0.9rem" }}>
            <strong style={{ display: "block", fontFamily: "var(--era-font-display)", fontSize: "1.35rem" }}>{metricValue(overviewState, today.eventsSoon)}</strong>
            <span style={{ fontSize: "0.78rem", color: "var(--era-text-secondary)" }}>события сегодня/завтра</span>
          </Card>
        </div>
      </div>
    </>
  );

  const tools = <>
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
  </>;

  const todoCard = (!goalsEnabled || homeFailed || todo.length > 0) && <Card style={{ display: "grid", gap: "0.65rem" }} aria-label="Нужно сделать">
        <div style={{ display: "flex", justifyContent: "space-between", gap: "0.75rem", alignItems: "center" }}>
          <strong style={{ fontSize: "1.05rem" }}>{goalsEnabled ? "Участники и события" : "Нужно сделать"}</strong>
          {homeFailed && (
            <button type="button" onClick={reloadHome}>
              Обновить
            </button>
          )}
        </div>
        {homeFailed && (
          <p style={{ margin: 0, color: "var(--era-error)", fontSize: "0.82rem", lineHeight: 1.45 }}>
            Часть данных не загрузилась. Обновите, чтобы не пропустить дела.
          </p>
        )}
        {!metricsReady && !homeFailed && <p style={{ margin: 0, color: "var(--era-text-muted)" }}>Проверяем вашу зону…</p>}
        {metricsReady && !homeFailed && todo.length === 0 && (
          <p style={{ margin: 0, color: "var(--era-text-secondary)", lineHeight: 1.45 }}>
            ✓ Срочных дел нет. Можно дать команде новую задачу.
          </p>
        )}
        {todo.map((item) => (
          <ActionCell
            key={item.key}
            title={item.title}
            description={item.description}
            badge={item.count}
            onClick={() => openSection(item.open)}
          />
        ))}
      </Card>;
  const below = (items: ReactNode) => <>
    {todoCard}
    <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem", minWidth: 0 }}>
      {goalsEnabled && (
        <ActionCell
          title="Цели и отчёт"
          description="Цели полугодия, моя эффективность, протоколы Совета"
          onClick={() => openSection("goals")}
        />
      )}
      {items}
    </div>
  </>;
  // Without a 2027 appointment the tools are the whole panel, so they stay open.
  const flat = <>{classic}{below(tools)}</>;

  return (
    <div className="era-page" style={{ padding: "1.25rem", display: "flex", flexDirection: "column", gap: "1rem" }}>
      {goalsEnabled
        ? <LeaderSpace onTask={onTask} start={start} onStarted={started} fallback={flat}
            more={below(<details className="era-more"><summary>Участники, события и медиа</summary>{tools}</details>)} />
        : flat}
    </div>
  );
}
