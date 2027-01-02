import { useCallback, useEffect, useState } from "react";
import { describeActionError, fetchMe, fetchProfile, nominateLeader, requestAccountDeletion } from "../api/client";
import { ActionCell } from "../components/ActionCell";
import { AppearanceSettings } from "../components/AppearanceSettings";
import { Avatar } from "../components/Avatar";
import { BottomSheet } from "../components/BottomSheet";
import { Card } from "../components/Card";
import { EmptyState } from "../components/EmptyState";
import { EventIcon } from "../components/icons";
import { MonoLabel } from "../components/MonoLabel";
import { Skeleton, SkeletonCard } from "../components/Skeleton";
import { StatusBanner } from "../components/StatusBanner";
import { useToast } from "../components/Toast";
import { useAsync } from "../hooks/useAsync";
import { addToHomeScreen, watchHomeScreenOffer } from "../telegram/webApp";
import { useEntranceClass } from "../motion/useEntrance";
import { CareerPortfolioScreen } from "./CareerPortfolioScreen";
import { ReferralScreen } from "./ReferralScreen";
import { CountUp } from "../components/CountUp";
import { pluralRu } from "../utils/plural";
import type { PortfolioEntry } from "../types/profile";
import { EditorBlocks } from "../components/EditorBlocks";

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
              <strong style={{ display: "block", overflowWrap: "anywhere" }}>{entry.title}</strong>
              {entry.description && <p style={{ margin: "0.25rem 0 0", color: "var(--era-text-muted)" }}>{entry.description}</p>}
              {(entry.status || entry.date_label) && <p style={{ margin: "0.3rem 0 0", color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>{[entry.status, entry.date_label].filter(Boolean).join(" · ")}</p>}
            </Card>
          ))}
        </div>
      )}
    </section>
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
  onOpenDevelopment?: () => void;
}

export function ProfileScreen({ isAdmin, isLeader, onEnterWorkspace, onOpenDevelopment }: ProfileScreenProps = {}) {
  const state = useAsync(fetchProfile, []);
  const me = useAsync(fetchMe, []);
  const rootClass = useEntranceClass(state.status === "ready" && me.status === "ready");
  const toast = useToast();
  const [showPortfolio, setShowPortfolio] = useState(false);
  const [showReferral, setShowReferral] = useState(false);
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

  const referralsEnabled = me.status === "ready" && me.data.features.referrals;
  const vectorEnabled = me.status === "ready" && me.data.features.vector;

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
  const registrations = data.registrations ?? [];
  const totalResults = Object.values(resultEntries).reduce((sum, entries) => sum + entries.length, 0);
  // История участия — только подтверждённые визиты и результаты (не заявки/регистрации).
  // Backend already limits tasks/volunteer to approved submissions; keep a
  // defensive match for both Russian labels and raw English codes.
  const confirmedResult = /выполн|подтвержд|заверш|одобрен|принят|approved|completed|verified|leader_approved/i;
  const timeline = Object.entries(resultEntries)
    .flatMap(([group, entries]) => entries.map((entry) => ({ ...entry, group })))
    .filter((entry) => Boolean(entry.date_label))
    .filter((entry) => {
      if (entry.group === "events") return true;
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

  return (
    <div className={rootClass} style={{ padding: "1.25rem 1rem var(--era-page-bottom-safe)", display: "flex", flexDirection: "column", gap: "1.5rem" }}>
      <EditorBlocks screen="profile" />
      <Card white>
        <div style={{ display: "flex", gap: "0.9rem", alignItems: "center" }}>
          <Avatar firstName={data.first_name} lastName={data.last_name} size="lg" />
          <div data-testid="profile-identity" style={{ minWidth: 0 }}>
            <MonoLabel tone="violet">Профиль</MonoLabel>
            <h1 style={{ margin: "0.25rem 0 0", fontFamily: "var(--era-font-display)", fontSize: "clamp(1.25rem, 6.6vw, 1.75rem)", overflowWrap: "break-word", hyphens: "auto" }}>{data.full_name || data.first_name}</h1>
            {data.city && <p data-testid="profile-location" style={{ margin: "0.25rem 0 0", color: "var(--era-text-secondary)" }}>{data.city}</p>}
          </div>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.6rem", marginTop: "1rem" }}>
          <div><strong style={{ display: "block", fontSize: "1.3rem" }}><CountUp value={data.stats.points ?? 0} seenKey="era.points.seen" /></strong><span style={{ color: "var(--era-text-muted)", fontSize: "0.75rem" }}>баллов</span></div>
          <div><strong style={{ display: "block", fontSize: "1.3rem" }}>{totalResults}</strong><span style={{ color: "var(--era-text-muted)", fontSize: "0.75rem" }}>{pluralRu(totalResults, "запись", "записи", "записей")} в обзоре</span></div>
        </div>
      </Card>

      <section>
        <h2 style={{ margin: "0 0 0.7rem", fontSize: "var(--era-text-xl)" }}>Мой вклад и опыт</h2>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.6rem" }}>
          {DASHBOARD_CELLS.map((cell) => (
            <button key={cell.key} type="button" onClick={() => setActiveCell(cell.key)} style={{ minHeight: 72, minWidth: 0, textAlign: "left", overflowWrap: "break-word", hyphens: "auto", padding: "0.8rem", borderRadius: "var(--era-radius-md)", background: "var(--era-surface)", border: "1px solid var(--era-border)" }}>
              <strong style={{ display: "block", fontSize: "clamp(0.875rem, 4.1vw, 1rem)" }}>{cell.label}</strong>
              <span style={{ display: "block", marginTop: "0.22rem", color: "var(--era-text-muted)", fontSize: "0.78rem" }}>{resultEntries[cell.key].length === 0
                ? "Пока нет"
                : `${resultEntries[cell.key].length} ${pluralRu(resultEntries[cell.key].length, "запись", "записи", "записей")}`}</span>
            </button>
          ))}
        </div>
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
                  <strong style={{ display: "block", marginTop: "0.15rem", overflowWrap: "anywhere" }}>{entry.title}</strong>
                  {entry.status && <span style={{ display: "block", marginTop: "0.15rem", color: "var(--era-text-secondary)", fontSize: "var(--era-text-sm)" }}>{entry.status}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section>
        <h2 style={{ margin: "0 0 0.7rem", fontSize: "var(--era-text-xl)" }}>Мои регистрации</h2>
        {registrations.length === 0 ? (
          <EmptyState
            icon={<EventIcon />}
            title="Активных регистраций нет"
            text="Выбери событие в афише, и запись появится здесь."
            actionLabel="Открыть афишу"
            onAction={() => { window.location.hash = "#/events"; }}
          />
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.55rem" }}>
            {registrations.slice(0, 6).map((entry, index) => (
              <Card key={`reg-${entry.title}-${entry.date_label}-${index}`} style={{ minWidth: 0, overflowWrap: "anywhere" }}>
                <strong style={{ display: "block", overflowWrap: "anywhere" }}>{entry.title}</strong>
                <p style={{ margin: "0.3rem 0 0", color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>{[entry.status, entry.date_label].filter(Boolean).join(" · ")}</p>
              </Card>
            ))}
          </div>
        )}
      </section>

      <section style={{ display: "flex", flexDirection: "column", gap: "0.55rem" }}>
        <h2 style={{ margin: "0 0 0.15rem", fontSize: "var(--era-text-xl)" }}>Ещё</h2>
        {canAddToHome && <ActionCell title="ЭРА на экран телефона" description="Иконка рядом с другими приложениями, открывает ЭРА сразу" onClick={addToHomeScreen} />}
        <ActionCell title="Моё портфолио" description="Резюме, сертификаты и подтверждённые результаты" onClick={() => setShowPortfolio(true)} />
        {/* The «Открытия» tab was removed (2026-12); its kept entries live here. */}
        <ActionCell title="Рейтинг" description="Результаты участников сообщества" onClick={() => { window.location.hash = "#/leaderboard"; }} />
        <ActionCell title="Баллы и сертификат" description="Баланс и сертификат «Участник ЭРА» за 1 000 баллов" onClick={() => { window.location.hash = "#/opportunities"; }} />
        {me.status === "ready" && me.data.features.surveys && <ActionCell title="Опросы" description="Твой голос в решениях сообщества" onClick={() => { window.location.hash = "#/surveys"; }} />}
        {vectorEnabled && onOpenDevelopment && <ActionCell title="Мой вектор" description="Личные цели, состояние и история развития" onClick={onOpenDevelopment} />}
        {referralsEnabled && <ActionCell title="Пригласить в ЭРА" description="Персональная ссылка и история приглашений" onClick={() => setShowReferral(true)} />}
        {me.status === "ready" && (
          <ActionCell
            title="Предложить в руководство"
            description="Отправь кандидатуру админам — они назначат пакет функций"
            onClick={() => setNominateOpen(true)}
          />
        )}
        {(isAdmin || isLeader) && onEnterWorkspace && (
          <ActionCell
            title={isAdmin ? "Управление ЭРА" : "Панель"}
            description={isAdmin ? "Рабочие инструменты и управление" : "Рабочая панель зоны: команда, задачи, пульс"}
            onClick={onEnterWorkspace}
          />
        )}
      </section>

      <AppearanceSettings />

      <section>
        <h2 style={{ margin: "0 0 0.7rem", fontSize: "var(--era-text-xl)" }}>Данные и конфиденциальность</h2>
        <Card>
          <button type="button" disabled={deletionRequested} onClick={() => setDeletionOpen(true)} style={{ color: "var(--era-error)", minHeight: 44, textAlign: "left" }}>
            {deletionRequested ? "Заявка на удаление отправлена" : "Запросить удаление аккаунта"}
          </button>
        </Card>
      </section>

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
    </div>
  );
}
