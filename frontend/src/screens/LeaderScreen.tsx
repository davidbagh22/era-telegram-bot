import { useEffect, useMemo, useState } from "react";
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

function yerevanTodayIso(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Yerevan",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

function addDaysIso(isoDate: string, days: number): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  const utc = Date.UTC(year, month - 1, day) + days * 86_400_000;
  return new Date(utc).toISOString().slice(0, 10);
}

function zoneLabel(overview: LeaderOverview | null): string {
  if (!overview) return "Ваша зона ответственности";
  const parts = [...overview.departments, ...overview.directions];
  if (parts.length === 0) {
    return "Зона пока не привязана к отделу или направлению — видны люди и события, доступные по вашей роли.";
  }
  return `Вы ведёте: ${parts.join(" · ")}`;
}

export function LeaderScreen() {
  const [section, setSection] = useState<LeaderSection | null>(null);
  const [overview, setOverview] = useState<LeaderOverview | null>(null);
  const [pendingApplications, setPendingApplications] = useState(0);
  const [pendingActivities, setPendingActivities] = useState(0);
  const [homeLoading, setHomeLoading] = useState(true);
  const [focusAssigneeId, setFocusAssigneeId] = useState<number | null>(null);

  useEffect(() => {
    if (section !== null) return;
    let active = true;
    setHomeLoading(true);
    void Promise.allSettled([
      fetchLeaderOverview(),
      fetchLeaderOpenTasks(),
      fetchLeaderActivities(),
    ]).then(([overviewResult, openTasksResult, activitiesResult]) => {
      if (!active) return;
      if (overviewResult.status === "fulfilled") setOverview(overviewResult.value);
      if (openTasksResult.status === "fulfilled") {
        const pending = openTasksResult.value.reduce(
          (sum, task) => sum + task.applications.filter((item) => item.status === "pending").length,
          0,
        );
        setPendingApplications(pending);
      }
      if (activitiesResult.status === "fulfilled") {
        setPendingActivities(activitiesResult.value.length);
      }
      setHomeLoading(false);
    });
    return () => {
      active = false;
    };
  }, [section]);

  const today = useMemo(() => {
    const todayIso = yerevanTodayIso();
    const tomorrowIso = addDaysIso(todayIso, 1);
    const tasks = overview?.tasks ?? [];
    const events = overview?.events ?? [];
    return {
      inReview: tasks.filter((task) => task.status === "review").length,
      overdue: tasks.filter((task) => task.status === "overdue").length,
      eventsSoon: events.filter((event) => event.event_date === todayIso || event.event_date === tomorrowIso).length,
      teamSize: overview?.participants.length ?? 0,
      pendingApplications,
      pendingActivities,
    };
  }, [overview, pendingApplications, pendingActivities]);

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

      <Card style={{ display: "grid", gap: "0.65rem" }}>
        <div>
          <strong style={{ fontSize: "1.05rem" }}>Сегодня</strong>
          <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-secondary)", fontSize: "0.82rem", lineHeight: 1.45 }}>
            Счётчики только по вашей зоне. Нажмите карточку, чтобы перейти к действию.
          </p>
        </div>
        {homeLoading && !overview ? (
          <p style={{ margin: 0, color: "var(--era-text-muted)" }}>Загрузка пульса зоны…</p>
        ) : (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem" }}>
            <MetricCard
              label="На проверке"
              value={today.inReview}
              tone={today.inReview > 0 ? "gold" : undefined}
              hint="Личные задачи, которые ждут вашего решения"
              onClick={() => openSection("overview")}
            />
            <MetricCard
              label="Заявки на задания"
              value={today.pendingApplications}
              tone={today.pendingApplications > 0 ? "violet" : undefined}
              hint="Кто откликнулся на открытое задание участникам"
              onClick={() => openSection("open-tasks")}
            />
            <MetricCard
              label="События сегодня/завтра"
              value={today.eventsSoon}
              hint="Мероприятия вашей зоны на ближайшие сутки"
              onClick={() => openSection("overview")}
            />
            <MetricCard
              label="Активности"
              value={today.pendingActivities}
              tone={today.pendingActivities > 0 ? "magenta" : undefined}
              hint="Сдачи по событиям на предпроверке"
              onClick={() => openSection("activities")}
            />
            <MetricCard
              label="Просрочено"
              value={today.overdue}
              tone={today.overdue > 0 ? "red" : undefined}
              hint="Ваши задачи с просроченным сроком"
              onClick={() => openSection("overview")}
            />
            <MetricCard
              label="В команде"
              value={today.teamSize}
              hint="Люди в контуре — отсюда задачи и сообщения"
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
