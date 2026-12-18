import "./home-quick-actions.css";
import { useEffect, useState } from "react";
import { fetchDailyQuote, fetchEvents } from "../api/client";
import { Avatar } from "../components/Avatar";
import { Card } from "../components/Card";
import { EmptyState } from "../components/EmptyState";
import { MonoLabel } from "../components/MonoLabel";
import { OrbitNavigator, type OrbitNodeKey } from "../components/OrbitNavigator";
import { LoadingRegion, Skeleton, SkeletonCard } from "../components/Skeleton";
import { StatusBanner } from "../components/StatusBanner";
import { useToast } from "../components/Toast";
import { TypographyFeedCard } from "../components/TypographyFeedCard";
import { useHome } from "../hooks/useHome";
import { useMotionPreference } from "../motion/MotionPreference";
import { useEntranceClass } from "../motion/useEntrance";
import type { EventItem } from "../types/activity";
import type { MiniAppUserSummary } from "../types/auth";
import { formatFeedDateLine, formatProjectFeedDate } from "../utils/feedDate";
import { displayProjectTitle } from "./projects/displayTitle";
import { EditorBlocks } from "../components/EditorBlocks";

interface HomeScreenProps {
  user: MiniAppUserSummary;
  onOpenProfile?: () => void;
  onOpenProgress?: () => void;
  onOpenDevelopment?: () => void;
  onOpenAssessments?: () => void;
  onOpenEvents?: () => void;
  onOpenEvent?: (id: number) => void;
  onOpenProject?: (id: number) => void;
  onOpenTask?: (id: number) => void;
  onOpenTasks?: () => void;
  onOpenWorkspace?: () => void;
  onOpenCommunity?: () => void;
  onOpenOpportunity?: (id: number) => void;
  onOpenProjects?: () => void;
}

type EventBoard = EventItem[] | "loading" | "error";

// Survives leaving and returning to Home so the board repaints instantly.
let cachedEventBoard: EventItem[] | null = null;

function greeting() {
  // Community lives in Yerevan; don't depend on the device clock's timezone.
  const hour = Number(
    new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Yerevan", hour: "2-digit", hourCycle: "h23" }).format(new Date()),
  );
  if (hour < 5) return "Доброй ночи";
  if (hour < 12) return "Доброе утро";
  if (hour < 18) return "Добрый день";
  return "Добрый вечер";
}

export function HomeScreen({
  user,
  onOpenProfile,
  onOpenProgress,
  onOpenDevelopment,
  onOpenAssessments,
  onOpenEvents,
  onOpenEvent,
  onOpenProject,
  onOpenTask,
  onOpenTasks,
  onOpenWorkspace,
  onOpenCommunity: _onOpenCommunity,
  onOpenOpportunity,
  onOpenProjects: _onOpenProjects,
}: HomeScreenProps) {
  void _onOpenCommunity;
  void _onOpenProjects;
  const home = useHome();
  const { liveBackground, motionAllowed, reducedMotion, setLiveBackground, toggleLiveBackground } = useMotionPreference();
  const toast = useToast();
  const [viewMode, setViewMode] = useState<"orbit" | "list">(() => {
    try { return localStorage.getItem("era.orbit.view") === "list" ? "list" : "orbit"; } catch { return "orbit"; }
  });
  const [dailyQuote, setDailyQuote] = useState("");
  const [eventBoard, setEventBoard] = useState<EventBoard>(() => cachedEventBoard ?? "loading");
  const rootClass = useEntranceClass(home.status === "ready");
  const [eventsTick, setEventsTick] = useState(0);

  useEffect(() => {
    let active = true;
    if (eventsTick > 0 || !cachedEventBoard) setEventBoard("loading");
    void fetchEvents("all").then((events) => {
      const visible = events.filter((event) =>
        ["approved", "published", "registration_open", "registration_closed"].includes(event.status),
      );
      cachedEventBoard = visible;
      if (active) setEventBoard(visible);
    }).catch(() => {
      if (active && !cachedEventBoard) setEventBoard("error");
    });
    return () => {
      active = false;
    };
  }, [eventsTick]);

  useEffect(() => {
    let active = true;
    void fetchDailyQuote().then((item) => {
      if (active) setDailyQuote(item.text);
    }).catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  // The primary destinations do not depend on the personalized Home response.
  const quickActions = (
    <section aria-label="Быстрые действия" className="era-home-quick-actions">
      <h2>Быстрые действия</h2>
      <div className="era-home-quick-grid">
        {onOpenEvents && (
          <button type="button" onClick={onOpenEvents}>
            <strong>Найти событие</strong>
            <span>Афиша и запись</span>
          </button>
        )}
        {onOpenTasks && (
          <button type="button" onClick={onOpenTasks}>
            <strong>Открыть задачи</strong>
            <span>Мои и доступные</span>
          </button>
        )}
        {onOpenWorkspace && (user.is_admin || user.is_leader) && (
          <button type="button" onClick={onOpenWorkspace}>
            <strong>{user.is_admin ? "Панель управления" : "Панель лидера"}</strong>
            <span>{user.is_admin ? "События, люди и рассылки" : "Команда и поручения"}</span>
          </button>
        )}
      </div>
    </section>
  );

  if (home.status === "loading") {
    return (
      <div className="era-page era-home-quick-fallback">
        {quickActions}
        <LoadingRegion
          label="Загрузка орбиты"
          style={{ padding: "1rem", display: "flex", flexDirection: "column", gap: "1rem" }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <Skeleton width={44} height={44} radius="50%" />
            <div style={{ flex: 1 }}><Skeleton height="1.1rem" width="58%" /></div>
          </div>
          <SkeletonCard />
          <SkeletonCard />
        </LoadingRegion>
      </div>
    );
  }

  if (home.status === "error") {
    return (
      <div className="era-page era-home-quick-fallback">
        {quickActions}
        <StatusBanner
          title="Не получилось загрузить главную"
          description="Можно открыть отдельные разделы или обновить главную."
          actionLabel="Обновить"
          onAction={home.reload}
        />
      </div>
    );
  }

  const { data } = home;
  const featuredEvent = data.featured_event;

  const upcomingEvents = Array.isArray(eventBoard)
    ? eventBoard.filter((event) => event.id !== featuredEvent?.id)
    : [];

  const nearestCards: EventItem[] = [];
  if (featuredEvent) nearestCards.push(featuredEvent);
  for (const event of upcomingEvents) {
    if (nearestCards.length >= 3) break;
    nearestCards.push(event);
  }

  const nextStepClick = (() => {
    if (!data.next_step) return undefined;
    const { kind, entity_id } = data.next_step;
    if (kind === "task" && entity_id != null && onOpenTask) return () => onOpenTask(entity_id);
    if (kind === "event" && entity_id != null && onOpenEvent) return () => onOpenEvent(entity_id);
    if (kind === "project" && entity_id != null && onOpenProject) return () => onOpenProject(entity_id);
    if (kind === "opportunity" && entity_id != null && onOpenOpportunity) return () => onOpenOpportunity(entity_id);
    if (kind === "growth" && onOpenProgress) return onOpenProgress;
    return undefined;
  })();

  // The featured event is known with the snapshot, so a next step that repeats
  // it is hidden from the first paint instead of collapsing after the board loads.
  const nextStepRepeatsNearest = data.next_step?.kind === "event"
    && data.next_step.entity_id != null
    && (featuredEvent?.id === data.next_step.entity_id
      || nearestCards.some((event) => event.id === data.next_step?.entity_id));

  const handleOrbitNode = (node: OrbitNodeKey) => {
    if (node === "vector") {
      onOpenAssessments?.();
      return;
    }
    if (node === "events") {
      onOpenEvents?.();
      return;
    }
    if (node === "ideas") {
      if (window.location.hash !== "#/ideas") window.location.hash = "#/ideas";
      return;
    }
    if (window.location.hash !== "#/teams") window.location.hash = "#/teams";
  };

  return (
    <div
      className={rootClass}
      style={{
        padding: "1.15rem 1.15rem var(--era-page-bottom-safe)",
        display: "flex",
        flexDirection: "column",
        gap: "1.5rem",
      }}
    >
      <header style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "0.6rem 0.75rem" }}>
        <div style={{ minWidth: 0, flex: "1 1 130px" }}>
          <MonoLabel tone="violet">ЭРА</MonoLabel>
          <h1 style={{ margin: "0.35rem 0 0", fontFamily: "var(--era-font-display)", fontSize: "1.55rem", lineHeight: 1.08, overflowWrap: "anywhere" }}>
            {greeting()}, {user.first_name}
          </h1>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: "0.45rem", flexShrink: 0 }}>
          <button
            type="button"
            onClick={() => {
              if (reducedMotion) {
                toast.show(
                  "Анимация отключена системной настройкой «Уменьшение движения». Отключите её в настройках телефона, чтобы включить живой фон.",
                  "system",
                );
                return;
              }
              if (liveBackground && !motionAllowed) {
                setLiveBackground(true);
                return;
              }
              toggleLiveBackground();
            }}
            aria-pressed={motionAllowed}
            aria-label={
              reducedMotion
                ? "Живой фон остановлен: включено уменьшение движения"
                : motionAllowed
                  ? "Живой фон играет — пауза живого фона"
                  : "Живой фон на паузе — включить живой фон"
            }
            data-motion-control="true"
            data-motion-state={reducedMotion ? "reduced-motion" : motionAllowed ? "playing" : "paused"}
            style={{
              minHeight: 44,
              minWidth: 44,
              padding: "0.35rem 0.7rem",
              borderRadius: "var(--era-radius-pill)",
              fontSize: "12px",
              fontWeight: 700,
              lineHeight: 1,
              whiteSpace: "nowrap",
              display: "inline-flex",
              alignItems: "center",
              gap: "0.35rem",
              border: `1px solid ${motionAllowed ? "var(--era-border-strong)" : "var(--era-border)"}`,
              background: motionAllowed ? "var(--era-selected)" : "var(--era-glass)",
              color: motionAllowed ? "var(--era-cyan)" : "var(--era-text-secondary)",
            }}
          >
            {reducedMotion ? (
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
                <circle cx="6" cy="6" r="4.5" stroke="currentColor" strokeWidth="1.5" />
                <line x1="3" y1="9" x2="9" y2="3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
              </svg>
            ) : motionAllowed ? (
              <svg width="12" height="12" viewBox="0 0 12 12" fill="currentColor" aria-hidden="true">
                <rect x="2" y="1.75" width="3" height="8.5" rx="1" />
                <rect x="7" y="1.75" width="3" height="8.5" rx="1" />
              </svg>
            ) : (
              <svg width="12" height="12" viewBox="0 0 12 12" fill="currentColor" aria-hidden="true">
                <path d="M3 1.8L10 6L3 10.2V1.8Z" />
              </svg>
            )}
            <span>{reducedMotion ? "Статика" : motionAllowed ? "Играет" : "Пауза"}</span>
          </button>
          <button
            type="button"
            onClick={onOpenProfile}
            aria-label="Открыть профиль"
            style={{
              minWidth: 44,
              width: 44,
              height: 44,
              minHeight: 44,
              padding: 0,
              border: 0,
              borderRadius: "50%",
              background: "transparent",
              boxShadow: "none",
            }}
          >
            <Avatar firstName={user.first_name} lastName={user.last_name} />
          </button>
        </div>
      </header>

      {quickActions}

      {!nextStepRepeatsNearest && (
        <section aria-label="У меня сейчас" style={{ display: "flex", flexDirection: "column", gap: ".65rem" }}>
          <MonoLabel>У меня сейчас</MonoLabel>
          {data.next_step ? (
            <Card gradient onClick={nextStepClick} style={{ padding: "1.15rem" }}>
              <strong style={{ display: "block", fontSize: "1.1rem" }}>{data.next_step.title}</strong>
              <p style={{ margin: ".4rem 0 0", color: "var(--era-text-secondary)", fontSize: ".9rem", lineHeight: 1.5 }}>
                {data.next_step.description}
              </p>
              {nextStepClick && (
                <span style={{ display: "block", marginTop: ".75rem", color: "var(--era-cyan)", fontWeight: 800, fontSize: ".85rem" }}>
                  {data.next_step.action_label} →
                </span>
              )}
            </Card>
          ) : (
            <Card onClick={onOpenEvents}>
              <strong>Выбери событие или предложи идею</strong>
              <p style={{ margin: ".35rem 0 0", color: "var(--era-text-secondary)", fontSize: ".9rem" }}>
                Первый шаг в орбите — живое участие.
              </p>
            </Card>
          )}
        </section>
      )}

      <section aria-label="Ближайшее" style={{ display: "flex", flexDirection: "column", gap: ".7rem" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: ".75rem" }}>
          <MonoLabel>Ближайшее</MonoLabel>
          {onOpenEvents && (
            <button type="button" className="era-btn-ghost" onClick={onOpenEvents}>
              Афиша →
            </button>
          )}
        </div>
        {eventBoard === "loading" && (
          <LoadingRegion label="Загрузка ближайшего">
            <SkeletonCard />
          </LoadingRegion>
        )}
        {eventBoard === "error" && (
          <EmptyState
            title="Расписание временно недоступно"
            text="Проверь соединение и обнови список."
            actionLabel="Обновить"
            onAction={() => setEventsTick((value) => value + 1)}
          />
        )}
        {Array.isArray(eventBoard) && nearestCards.length === 0 && (
          data.active_project && onOpenProject ? (
            <TypographyFeedCard
              title={displayProjectTitle(data.active_project.title)}
              dateLine={formatProjectFeedDate({
                proposedDate: data.active_project.proposed_date,
                proposedTime: data.active_project.proposed_time,
                dateIsTentative: data.active_project.date_is_tentative,
              })}
              onClick={() => onOpenProject(data.active_project!.id)}
            />
          ) : data.active_task && onOpenTask ? (
            <Card onClick={() => onOpenTask(data.active_task!.id)}>
              <strong>{data.active_task.title}</strong>
              <p style={{ margin: ".25rem 0 0", color: "var(--era-text-secondary)" }}>Открыть задание</p>
            </Card>
          ) : (
            <EmptyState text="Пока нет ближайших мероприятий." />
          )
        )}
        {nearestCards.map((event) => (
          <TypographyFeedCard
            key={event.id}
            title={event.title}
            dateLine={formatFeedDateLine({ date: event.event_date, time: event.event_time, endTime: event.end_time })}
            onClick={onOpenEvent ? () => onOpenEvent(event.id) : onOpenEvents}
          />
        ))}
      </section>

      <EditorBlocks screen={viewMode} />
      <section aria-label="Твоя орбита" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "0.5rem 0.75rem" }}>
          <h2 style={{ margin: 0, fontFamily: "var(--era-font-display)", fontSize: "1.35rem" }}>Твоя орбита</h2>
          <div
            role="group"
            aria-label="Вид орбиты"
            style={{
              display: "inline-flex",
              padding: "0.2rem",
              borderRadius: "var(--era-radius-pill)",
              border: "1px solid var(--era-border)",
              background: "var(--era-surface)",
            }}
          >
            {(["orbit", "list"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                aria-pressed={viewMode === mode}
                onClick={() => {
                  setViewMode(mode);
                  try { localStorage.setItem("era.orbit.view", mode); } catch { /* private mode */ }
                }}
                style={{
                  minHeight: 36,
                  padding: "0.3rem 0.7rem",
                  border: "none",
                  borderRadius: "var(--era-radius-pill)",
                  background: viewMode === mode ? "var(--era-selected)" : "transparent",
                  color: viewMode === mode ? "var(--era-cyan)" : "var(--era-text-secondary)",
                  fontSize: "0.78rem",
                  fontWeight: 700,
                }}
              >
                {mode === "orbit" ? "Орбита" : "Список"}
              </button>
            ))}
          </div>
        </div>

        {reducedMotion && (
          <p
            role="status"
            data-testid="reduced-motion-notice"
            style={{
              margin: 0,
              padding: "0.55rem 0.75rem",
              borderRadius: "var(--era-radius-md)",
              border: "1px solid var(--era-border)",
              background: "var(--era-glass)",
              color: "var(--era-text-secondary)",
              fontSize: "var(--era-text-xs)",
              lineHeight: 1.45,
            }}
          >
            Анимация остановлена: на устройстве включено «Уменьшение движения» (Настройки → Универсальный доступ → Движение).
          </p>
        )}

        {viewMode === "orbit" ? (
          <OrbitNavigator onSelect={handleOrbitNode} />
        ) : (
          <div style={{ display: "grid", gap: "0.55rem" }}>
            {(
              [
                { key: "vector" as const, label: "Мой вектор", hint: "Психологические тесты" },
                { key: "events" as const, label: "События", hint: "Афиша и записи" },
                { key: "ideas" as const, label: "Идеи", hint: "Предложить проект" },
                { key: "teams" as const, label: "Команды", hint: "Проектные команды" },
              ]
            ).map((item) => (
              <button
                key={item.key}
                type="button"
                onClick={() => handleOrbitNode(item.key)}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: "0.75rem",
                  padding: "0.9rem 1rem",
                  borderRadius: "var(--era-radius-lg)",
                  border: "1px solid var(--era-border)",
                  background: "var(--era-glass)",
                  textAlign: "left",
                }}
              >
                <span>
                  <strong style={{ display: "block" }}>{item.label}</strong>
                  <span style={{ color: "var(--era-text-faint)", fontSize: "0.8rem" }}>{item.hint}</span>
                </span>
                <span aria-hidden="true" style={{ color: "var(--era-cyan)" }}>→</span>
              </button>
            ))}
          </div>
        )}
      </section>

      {dailyQuote && (
        <Card style={{ borderLeft: "3px solid var(--era-primary)", padding: "1rem" }}>
          <MonoLabel>Новое</MonoLabel>
          <p style={{ margin: ".45rem 0 0", lineHeight: 1.55, color: "var(--era-text-secondary)" }}>«{dailyQuote}»</p>
        </Card>
      )}

      {user.features.vector && onOpenDevelopment && (
        <Card onClick={onOpenDevelopment} style={{ padding: "1.05rem" }}>
          <MonoLabel>Мой вектор</MonoLabel>
          <strong style={{ display: "block", marginTop: ".3rem" }}>Интересы и направление роста</strong>
          <p style={{ margin: ".3rem 0 0", color: "var(--era-text-secondary)", fontSize: ".85rem" }}>
            Личные ответы остаются в вашем профиле.
          </p>
          <span style={{ display: "block", marginTop: ".55rem", color: "var(--era-cyan)", fontWeight: 800, fontSize: ".85rem" }}>
            Открыть мой вектор →
          </span>
        </Card>
      )}

      {user.features.vector && onOpenAssessments && (
        <Card gradient onClick={onOpenAssessments} style={{ padding: "1.05rem" }}>
          <strong style={{ display: "block", fontSize: "1.05rem" }}>Узнай свой профиль · 3 мин</strong>
          <span style={{ display: "block", marginTop: ".55rem", color: "var(--era-cyan)", fontWeight: 800, fontSize: ".85rem" }}>
            Пройти →
          </span>
        </Card>
      )}

      {(data.tasks_available_count > 0 || data.tasks_in_progress_count > 0 || data.active_task) && onOpenTasks && (
        <Card onClick={onOpenTasks}>
          <strong>
            {data.tasks_in_progress_count > 0
              ? `В работе: ${data.tasks_in_progress_count}`
              : `Доступно задач: ${data.tasks_available_count}`}
          </strong>
          <p style={{ margin: ".3rem 0 0", color: "var(--era-text-secondary)", fontSize: ".85rem" }}>
            Открыть задания
          </p>
        </Card>
      )}
    </div>
  );
}
