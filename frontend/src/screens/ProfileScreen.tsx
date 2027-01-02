import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { describeActionError, fetchMe, fetchProfile, nominateLeader, requestAccountDeletion } from "../api/client";
import { ActionCell } from "../components/ActionCell";
import { AppearanceSettings } from "../components/AppearanceSettings";
import { BottomSheet } from "../components/BottomSheet";
import { Card } from "../components/Card";
import { EmptyState } from "../components/EmptyState";
import { ParticipationModeControl } from "../components/ParticipationModeControl";
import { Mascot } from "../components/Mascot";
import { MenuTiles, type MenuTile } from "../components/MenuTiles";
import { MenuRow } from "../components/MenuRow";
import { Skeleton, SkeletonCard } from "../components/Skeleton";
import { StatusBanner } from "../components/StatusBanner";
import { useToast } from "../components/Toast";
import { VectorTestsCard } from "../components/VectorTestsCard";
import { useAsync } from "../hooks/useAsync";
import { addToHomeScreen, watchHomeScreenOffer } from "../telegram/webApp";
import { useEntranceClass } from "../motion/useEntrance";
import { CareerPortfolioScreen } from "./CareerPortfolioScreen";
import { PARTICIPANT_CERTIFICATE_POINTS } from "./opportunities/CertificatesPanel";
import { fetchTestPath } from "../api/development";
import type { ContributionKind, TestPath } from "../types/development";
import { ReferralScreen } from "./ReferralScreen";
import { CountUp } from "../components/CountUp";
import { yerevanTodayIso } from "../utils/feedDate";
import { FLAME_STAGES, flameStage } from "../utils/flameStage";
import { plainTitle } from "../utils/plainTitle";
import { pluralRu } from "../utils/plural";
import type { PortfolioEntry } from "../types/profile";
import { EditorBlocks } from "../components/EditorBlocks";

const FLAME_SEEN_KEY = "era.flame.stage";

type ProfileView = "main" | "history" | "settings";

type DashboardCell = "projects" | "events" | "tasks" | "volunteer" | "leadership" | "achievements";

const DASHBOARD_CELLS: { key: DashboardCell; label: string; title: string }[] = [
  { key: "projects", label: "Проекты", title: "Проекты" },
  { key: "events", label: "События", title: "События" },
  { key: "tasks", label: "Задачи", title: "Задачи" },
  { key: "volunteer", label: "Волонтёрство", title: "Волонтёрство" },
  { key: "leadership", label: "Лидерство", title: "Лидерство" },
  { key: "achievements", label: "Достижения", title: "Достижения" },
];

function PortfolioSection({ title, entries }: { title: string; entries: PortfolioEntry[] }) {
  return (
    <section>
      <h2 style={{ margin: "0 0 0.75rem", fontSize: "var(--era-text-xl)" }}>{title}</h2>
      {entries.length === 0 ? <EmptyState text="Здесь пока нет подтверждённых записей." /> : (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
          {entries.map((entry, index) => (
            <Card key={`${entry.title}-${index}`} style={{ minWidth: 0, overflowWrap: "anywhere" }}>
              <strong style={{ display: "block", overflowWrap: "anywhere" }}>{plainTitle(entry.title)}</strong>
              {entry.description && <p style={{ margin: "0.25rem 0 0", color: "var(--era-text-muted)" }}>{entry.description}</p>}
              {(entry.status || entry.date_label) && <p style={{ margin: "0.3rem 0 0", color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>{[entry.status, entry.date_label].filter(Boolean).join(" · ")}</p>}
            </Card>
          ))}
        </div>
      )}
    </section>
  );
}

/** Where an empty contribution cell leads: the place to make the first record. */
const FIRST_STEP: Record<DashboardCell, { label: string; hash: string }> = {
  projects: { label: "Найти проект", hash: "#/projects" },
  events: { label: "Выбрать событие", hash: "#/events" },
  tasks: { label: "Взять задачу", hash: "#/tasks" },
  volunteer: { label: "Помочь на событии", hash: "#/events" },
  leadership: { label: "Собрать команду", hash: "#/teams" },
  achievements: { label: "Мой сертификат", hash: "#/opportunities" },
};

function SubPage({ title, onBack, children }: { title: string; onBack: () => void; children: ReactNode }) {
  return (
    <div className="era-page" style={{ padding: "1.25rem 1rem var(--era-page-bottom-safe)", display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      <button type="button" onClick={onBack} style={{ alignSelf: "flex-start", minHeight: 44 }}>← Назад</button>
      <h1 style={{ margin: 0, fontFamily: "var(--era-font-display)", fontSize: "1.5rem" }}>{title}</h1>
      {children}
    </div>
  );
}

function dateOrder(value: string): number {
  const [day, month, year] = value.split(".").map(Number);
  if (!day || !month || !year) return 0;
  return new Date(year, month - 1, day).getTime();
}

interface ProfileScreenProps {
  isAdmin?: boolean;
  isLeader?: boolean;
  onEnterWorkspace?: () => void;
}

export function ProfileScreen({ isAdmin, isLeader, onEnterWorkspace }: ProfileScreenProps = {}) {
  const state = useAsync(fetchProfile, []);
  const me = useAsync(fetchMe, []);
  const rootClass = useEntranceClass(state.status === "ready" && me.status === "ready");
  const toast = useToast();
  const [showPortfolio, setShowPortfolio] = useState(false);
  const [showReferral, setShowReferral] = useState(false);
  const [view, setView] = useState<ProfileView>("main");
  const [activeCell, setActiveCell] = useState<DashboardCell | null>(null);
  const [deletionOpen, setDeletionOpen] = useState(false);
  const [requestingDeletion, setRequestingDeletion] = useState(false);
  const [deletionRequested, setDeletionRequested] = useState(false);
  const [nominateOpen, setNominateOpen] = useState(false);
  const [nominateReason, setNominateReason] = useState("");
  const [nominating, setNominating] = useState(false);
  const [canAddToHome, setCanAddToHome] = useState(false);

  useEffect(
    () => watchHomeScreenOffer(setCanAddToHome, () => toast.show("Иконка ЭРА на экране телефона", "success")),
    [toast],
  );

  const [testPath, setTestPath] = useState<TestPath | null>(null);
  const [testsFailed, setTestsFailed] = useState(false);
  const [mascotTaps, setMascotTaps] = useState(0);
  const [grown, setGrown] = useState(false);
  const stage = me.status === "ready" ? flameStage(me.data) : 0;
  const talkToMascot = () => setMascotTaps((current) => current + 1);
  const [earnedPoints, setEarnedPoints] = useState(0);
  const vectorEnabled = me.status === "ready" && me.data.features.vector;
  const referralsEnabled = me.status === "ready" && me.data.features.referrals;

  // A higher role since the last visit: the flame says so once.
  const roleKnown = me.status === "ready";
  useEffect(() => {
    if (!roleKnown) return;
    try {
      const seen = localStorage.getItem(FLAME_SEEN_KEY);
      localStorage.setItem(FLAME_SEEN_KEY, String(stage));
      if (seen !== null && Number(seen) < stage) setGrown(true);
    } catch { /* private mode */ }
  }, [roleKnown, stage]);

  useEffect(() => {
    if (!vectorEnabled) return;
    let active = true;
    // The tests are an extra here: if they cannot load, the rest of «Я» stays usable.
    void fetchTestPath().then((value) => { if (active) setTestPath(value); }).catch(() => { if (active) setTestsFailed(true); });
    return () => { active = false; };
  }, [vectorEnabled]);

  // Each inner page starts at its top, not at the scroll of the previous one.
  useEffect(() => { window.scrollTo(0, 0); }, [view, activeCell]);

  const handleRequestDeletion = useCallback(async () => {
    setRequestingDeletion(true);
    try {
      await requestAccountDeletion();
      setDeletionRequested(true);
      setDeletionOpen(false);
      toast.show("Заявка на удаление отправлена", "success");
    } catch {
      toast.show("Не удалось отправить заявку.", "error");
    } finally {
      setRequestingDeletion(false);
    }
  }, [toast]);

  if (showReferral && referralsEnabled) return <ReferralScreen onBack={() => setShowReferral(false)} />;
  if (showPortfolio) return <CareerPortfolioScreen onBack={() => setShowPortfolio(false)} />;

  if (state.status === "loading" || me.status === "loading") {
    return (
      <div className="era-page" style={{ padding: "1.25rem", display: "flex", flexDirection: "column", gap: "1rem" }}>
        <div style={{ display: "flex", gap: "0.75rem", alignItems: "center" }}><Skeleton width={48} height={48} radius="50%" /><Skeleton height="1.1rem" width="50%" /></div>
        <SkeletonCard /><SkeletonCard />
      </div>
    );
  }

  if (state.status === "error") {
    return (
      <StatusBanner
        title="Не удалось загрузить профиль"
        description="Проверь соединение и обнови экран."
        actionLabel="Обновить"
        onAction={state.reload}
      />
    );
  }

  const { data } = state;
  const resultEntries = {
    projects: data.projects,
    events: data.events,
    tasks: data.tasks,
    volunteer: data.volunteer,
    leadership: data.leadership,
    // Badges are hidden unless the module is switched back on (2026-12).
    achievements: [...(me.status === "ready" && me.data.features.badges ? data.badges : []), ...data.certificates, ...data.recommendations],
  } satisfies Record<DashboardCell, PortfolioEntry[]>;
  // Only what is still ahead: a past event leaves the list by itself.
  const startOfToday = dateOrder(yerevanTodayIso().split("-").reverse().join("."));
  const upcoming = (data.registrations ?? [])
    .filter((entry) => dateOrder(entry.date_label) >= startOfToday)
    .sort((a, b) => dateOrder(a.date_label) - dateOrder(b.date_label))
    .slice(0, 3);
  const totalResults = Object.values(resultEntries).reduce((sum, entries) => sum + entries.length, 0);
  // История участия — только подтверждённые визиты и результаты (не заявки/регистрации).
  // Backend already limits tasks/volunteer to approved submissions; keep a
  // defensive match for both Russian labels and raw English codes.
  const confirmedResult = /выполн|подтвержд|заверш|одобрен|принят|approved|completed|verified|leader_approved/i;
  const finishedTests = (testPath?.tests ?? []).filter((item) => item.done && item.finished_at).map((item) => ({
    title: `Тест «${item.title}»`,
    status: "Пройден",
    date_label: new Date(item.finished_at!).toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit", year: "numeric" }),
    group: "tests",
  }));
  const fits = new Set<string>(testPath?.fits ?? []);
  const timeline = [
    ...Object.entries(resultEntries).flatMap(([group, entries]) => entries.map((entry) => ({ ...entry, group }))),
    ...finishedTests,
  ]
    .filter((entry) => Boolean(entry.date_label))
    .filter((entry) => {
      if (entry.group === "events" || entry.group === "tests") return true;
      if (entry.group === "tasks" || entry.group === "volunteer") return confirmedResult.test(entry.status);
      if (entry.group === "achievements" || entry.group === "leadership") return true;
      if (entry.group === "projects") return /подтвержд|заверш|вклад|completed|verified/i.test(entry.status);
      return false;
    })
    .sort((a, b) => dateOrder(b.date_label) - dateOrder(a.date_label))
    .slice(0, 8);

  if (activeCell) {
    const config = DASHBOARD_CELLS.find((item) => item.key === activeCell);
    return (
      <div className="era-page" style={{ padding: "1.25rem 1rem var(--era-page-bottom-safe)", display: "flex", flexDirection: "column", gap: "1rem" }}>
        <button type="button" onClick={() => setActiveCell(null)} style={{ alignSelf: "flex-start", minHeight: 44 }}>← Назад</button>
        <PortfolioSection title={config?.title ?? "Результаты"} entries={resultEntries[activeCell]} />
      </div>
    );
  }

  if (view === "history") {
    return (
      <SubPage title="Мой вклад и история" onBack={() => setView("main")}>
      <section>
        <h2 style={{ margin: "0 0 0.7rem", fontSize: "var(--era-text-xl)" }}>Мой вклад и опыт</h2>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.6rem" }}>
          {DASHBOARD_CELLS.map((cell) => (
            <button key={cell.key} type="button" onClick={() => { if (resultEntries[cell.key].length === 0) window.location.hash = FIRST_STEP[cell.key].hash; else setActiveCell(cell.key); }} style={{ minHeight: 72, minWidth: 0, textAlign: "left", overflowWrap: "break-word", hyphens: "auto", padding: "0.8rem", borderRadius: "var(--era-radius-md)", background: "var(--era-surface)", border: fits.has(cell.key) ? "1.5px solid var(--era-primary)" : "1px solid var(--era-border)" }}>
              <strong style={{ display: "block", fontSize: "clamp(0.875rem, 4.1vw, 1rem)" }}>{cell.label}</strong>
              <span style={{ display: "block", marginTop: "0.22rem", color: "var(--era-text-muted)", fontSize: "0.78rem" }}>{resultEntries[cell.key].length === 0
                ? `${FIRST_STEP[cell.key].label} →`
                : `${resultEntries[cell.key].length} ${pluralRu(resultEntries[cell.key].length, "запись", "записи", "записей")}`}</span>
              {fits.has(cell.key) && <span style={{ display: "block", marginTop: "0.35rem", color: "var(--era-cyan)", fontSize: "0.75rem", fontWeight: 700 }}>Тебе подходит</span>}
            </button>
          ))}
        </div>
        {vectorEnabled && testPath && fits.size === 0 && testPath.next && (
          <p style={{ margin: "0.7rem 0 0", color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>Пройди тест «Что мне действительно интересно?», и здесь будет видно, какой вклад тебе ближе.</p>
        )}
      </section>

      <section>
        <h2 style={{ margin: "0 0 0.7rem", fontSize: "var(--era-text-xl)" }}>История участия</h2>
        {timeline.length === 0 ? <EmptyState text="История появится после первых подтверждённых посещений и результатов." /> : (
          <div style={{ display: "flex", flexDirection: "column", gap: "0" }}>
            {timeline.map((entry, index) => (
              <div key={`${entry.group}-${entry.title}-${entry.date_label}-${index}`} style={{ display: "grid", gridTemplateColumns: "1.25rem 1fr", gap: "0.65rem", minWidth: 0 }}>
                <div style={{ position: "relative", display: "flex", justifyContent: "center" }}>
                  <span style={{ width: 8, height: 8, borderRadius: "50%", marginTop: "0.45rem", background: "var(--era-violet)", zIndex: 1 }} />
                  {index < timeline.length - 1 && <span style={{ position: "absolute", top: "0.9rem", bottom: "-0.15rem", width: 1, background: "var(--era-border)" }} />}
                </div>
                <div style={{ paddingBottom: "0.9rem", minWidth: 0 }}>
                  <span style={{ color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>{entry.date_label}</span>
                  <strong style={{ display: "block", marginTop: "0.15rem", overflowWrap: "anywhere" }}>{plainTitle(entry.title)}</strong>
                  {entry.status && <span style={{ display: "block", marginTop: "0.15rem", color: "var(--era-text-secondary)", fontSize: "var(--era-text-sm)" }}>{entry.status}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
      </SubPage>
    );
  }

  if (view === "settings") {
    return (
      <SubPage title="Настройки" onBack={() => setView("main")}>
        <ParticipationModeControl />
        <AppearanceSettings />
        <Card style={{ padding: 0, overflow: "hidden" }}>
          <MenuRow first title="Предложить в руководство" onClick={() => setNominateOpen(true)} />
          <MenuRow danger title={deletionRequested ? "Заявка на удаление отправлена" : "Запросить удаление аккаунта"} disabled={deletionRequested} onClick={() => setDeletionOpen(true)} />
        </Card>
      <BottomSheet open={deletionOpen} onClose={() => setDeletionOpen(false)} title="Запросить удаление аккаунта?">
        <p style={{ margin: "0 0 1rem", color: "var(--era-text-muted)" }}>После проверки личные данные будут обезличены, а аккаунт архивирован.</p>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem" }}>
          <button type="button" onClick={() => setDeletionOpen(false)}>Отмена</button>
          <button type="button" className="era-btn-primary" disabled={requestingDeletion} onClick={handleRequestDeletion}>{requestingDeletion ? "Отправляем…" : "Отправить"}</button>
        </div>
      </BottomSheet>

      <BottomSheet open={nominateOpen} onClose={() => setNominateOpen(false)} title="Предложить в руководство">
        <p style={{ margin: "0 0 0.75rem", color: "var(--era-text-muted)", fontSize: "0.9rem", lineHeight: 1.45 }}>
          Сейчас отправляется твоя кандидатура. Админ назначит должность и пакеты функций вручную.
        </p>
        <textarea
          value={nominateReason}
          onChange={(event) => setNominateReason(event.target.value)}
          placeholder="Почему ты готов взять ответственность (минимум 8 символов)"
          rows={4}
        />
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem", marginTop: "0.75rem" }}>
          <button type="button" onClick={() => setNominateOpen(false)}>Отмена</button>
          <button
            type="button"
            className="era-btn-primary"
            disabled={nominating || nominateReason.trim().length < 8 || me.status !== "ready"}
            onClick={() => {
              if (me.status !== "ready") return;
              setNominating(true);
              void nominateLeader(me.data.id, nominateReason.trim())
                .then(() => {
                  toast.show("Предложение отправлено админам", "success");
                  setNominateOpen(false);
                  setNominateReason("");
                })
                .catch((error) => toast.show(describeActionError(error), "error"))
                .finally(() => setNominating(false));
            }}
          >
            {nominating ? "Отправляем…" : "Отправить"}
          </button>
        </div>
      </BottomSheet>
      </SubPage>
    );
  }

  const points = (data.stats.points ?? 0) + earnedPoints;
  const pointsLeft = PARTICIPANT_CERTIFICATE_POINTS - points;
  const flame = FLAME_STAGES[stage];
  const testsLeft = testPath ? testPath.total - testPath.done : 0;
  const mascotLines = [
    `Привет, ${data.first_name}! Я Огонёк.`,
    `Твоя роль: ${flame.role}. Поэтому моё пламя ${flame.colour}.${stage < FLAME_STAGES.length - 1 ? " С новой ролью я вырасту." : ""}`,
    testsLeft > 0
      ? `До полной карты ${testsLeft} ${pluralRu(testsLeft, "тест", "теста", "тестов")}. Пройдём?`
      : upcoming.length > 0 ? "Скоро увидимся на событии!" : "Загляни в «Афишу», там есть куда сходить.",
    pointsLeft > 0 ? `Ещё ${pointsLeft.toLocaleString("ru-RU")} ${pluralRu(pointsLeft, "балл", "балла", "баллов")}, и сертификат твой.` : "Сертификат уже твой. Горжусь!",
  ];
  const mascotLine = mascotTaps > 0
    ? mascotLines[(mascotTaps - 1) % mascotLines.length]
    : grown ? `Новая роль: ${flame.role}! Я вырос и сменил цвет.` : null;
  const certificateProgress = Math.min(100, Math.max(0, Math.round((points / PARTICIPANT_CERTIFICATE_POINTS) * 100)));
  const menu: MenuTile[] = [
    { icon: "history" as const, title: "Мой вклад и история", value: totalResults > 0 ? `${totalResults} ${pluralRu(totalResults, "запись", "записи", "записей")}` : undefined, onClick: () => setView("history") },
    ...(vectorEnabled ? [{ icon: "vector" as const, title: "Мой вектор", onClick: () => { window.location.hash = "#/development"; } }] : []),
    { icon: "portfolio" as const, title: "Моё портфолио", onClick: () => setShowPortfolio(true) },
    // The «Открытия» tab was removed (2026-12); its kept entries live here.
    { icon: "rating" as const, title: "Рейтинг", onClick: () => { window.location.hash = "#/leaderboard"; } },
    ...(me.status === "ready" && me.data.features.surveys ? [{ icon: "surveys" as const, title: "Опросы", onClick: () => { window.location.hash = "#/surveys"; } }] : []),
    ...(referralsEnabled ? [{ icon: "invite" as const, title: "Пригласить в ЭРА", onClick: () => setShowReferral(true) }] : []),
    ...(canAddToHome ? [{ icon: "phone" as const, title: "ЭРА на экран телефона", onClick: addToHomeScreen }] : []),
    { icon: "settings" as const, title: "Настройки", onClick: () => setView("settings") },
  ];

  return (
    <div className={rootClass} style={{ padding: "1.25rem 1rem var(--era-page-bottom-safe)", display: "flex", flexDirection: "column", gap: "1rem" }}>
      <EditorBlocks screen="profile" />
      <Card white>
        <div style={{ display: "flex", gap: "0.9rem", alignItems: "center" }}>
          <button type="button" aria-label="Огонёк ЭРА" onClick={talkToMascot} style={{ flex: "none", minHeight: 0, padding: 0, border: 0, background: "transparent", boxShadow: "none" }}>
            <Mascot size={76 + stage * 6} stage={stage} joy={mascotTaps + (grown ? 1 : 0)} />
          </button>
          <div data-testid="profile-identity" style={{ minWidth: 0 }}>
            <h1 style={{ margin: 0, fontFamily: "var(--era-font-display)", fontSize: "clamp(1.25rem, 6.6vw, 1.75rem)", overflowWrap: "break-word", hyphens: "auto" }}>{data.full_name || data.first_name}</h1>
            {data.city && <p data-testid="profile-location" style={{ margin: "0.25rem 0 0", color: "var(--era-text-secondary)" }}>{data.city}</p>}
            <p role="status" style={{ margin: 0 }}>{mascotLine && <span key={mascotTaps} className="era-mascot-line" style={{ display: "block", marginTop: "0.3rem", color: "var(--era-text-secondary)", fontSize: "var(--era-text-sm)", lineHeight: 1.35 }}>{mascotLine}</span>}</p>
          </div>
        </div>
        <button
          type="button"
          data-testid="profile-points"
          onClick={() => { window.location.hash = "#/opportunities"; }}
          style={{ width: "100%", minHeight: 44, marginTop: "1rem", padding: 0, border: 0, borderRadius: 0, background: "transparent", boxShadow: "none", color: "inherit", textAlign: "left", fontWeight: 400 }}
        >
          <span style={{ display: "flex", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", gap: "0.2rem 0.75rem" }}>
            <span><strong style={{ fontSize: "1.3rem" }}><CountUp value={points} seenKey="era.points.seen" /></strong> {pluralRu(points, "балл", "балла", "баллов")}</span>
            <span style={{ color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>{pointsLeft > 0 ? `до сертификата ${pointsLeft.toLocaleString("ru-RU")}` : "Мой сертификат"} →</span>
          </span>
          <span aria-hidden="true" style={{ display: "block", height: 6, marginTop: "0.55rem", borderRadius: 999, background: "rgba(11, 10, 46, 0.12)", overflow: "hidden" }}>
            <span style={{ display: "block", width: `${certificateProgress}%`, height: "100%", borderRadius: 999, background: "var(--era-primary)" }} />
          </span>
        </button>
      </Card>

      {(isAdmin || isLeader) && onEnterWorkspace && (
        <ActionCell
          title={isAdmin ? "Управление ЭРА" : "Панель"}
          description={isAdmin ? "Рабочие инструменты и управление" : "Рабочая панель зоны: команда, задачи, пульс"}
          onClick={onEnterWorkspace}
        />
      )}

      {vectorEnabled && !testsFailed && (
        <VectorTestsCard
          path={testPath}
          stage={stage}
          onPath={setTestPath}
          onPoints={(value) => setEarnedPoints((current) => current + value)}
          onOpenVector={() => { window.location.hash = "#/development"; }}
          onOpenContribution={(kind: ContributionKind) => { window.location.hash = FIRST_STEP[kind].hash; }}
        />
      )}

      {upcoming.length > 0 && (
        <section>
          <h2 style={{ margin: "0 0 0.55rem", fontSize: "var(--era-text-lg)" }}>Ты идёшь</h2>
          <div style={{ display: "grid", gap: "0.6rem" }}>
            {upcoming.map((entry, index) => {
              const date = new Date(dateOrder(entry.date_label));
              return (
                <button key={`${entry.title}-${entry.date_label}-${index}`} type="button" onClick={() => { window.location.hash = "#/events"; }} style={{ width: "100%", minWidth: 0, padding: "0.7rem", display: "flex", alignItems: "center", gap: "0.85rem", textAlign: "left", borderRadius: "var(--era-radius-lg)", background: "var(--era-surface)", border: "1px solid var(--era-border)" }}>
                  <span style={{ flex: "none", minWidth: 54, padding: "0.4rem 0.3rem", borderRadius: 15, background: "#fff", color: "#0B0A2E", textAlign: "center", lineHeight: 1.1 }}>
                    <span style={{ display: "block", fontFamily: "var(--era-font-display)", fontSize: "1.3rem", fontWeight: 700 }}>{date.getDate()}</span>
                    <span style={{ fontSize: "0.75rem", fontWeight: 600 }}>{date.toLocaleDateString("ru-RU", { month: "short" }).replace(".", "")}</span>
                  </span>
                  <span style={{ flex: 1, minWidth: 0 }}>
                    <strong style={{ display: "block", overflowWrap: "anywhere" }}>{plainTitle(entry.title)}</strong>
                    {/ожидан/i.test(entry.status) && <span style={{ color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>{entry.status}</span>}
                  </span>
                </button>
              );
            })}
          </div>
        </section>
      )}

      <MenuTiles items={menu} />
    </div>
  );
}
