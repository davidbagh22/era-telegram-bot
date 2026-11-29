import { useEffect, useRef, useState } from "react";
import {
  downloadAnalyticsSectionTable,
  downloadFullAnalyticsReport,
  fetchAdminAnalyticsDetails,
  fetchEraEfficiency,
  fetchOrganizationHealth,
  fetchAnalyticsV2,
  checkAnalyticsSources,
  fetchAnalyticsReports,
  sendAnalyticsReportToChat,
  type AnalyticsDetailSection,
  type HealthMetric,
  type TelegramAnalyticsSource,
  type AnalyticsV2Snapshot,
} from "../../api/adminAnalytics";
import { fetchAdminAnalyticsSummary } from "../../api/client";
import { fetchMediaAnalytics } from "../../api/media";
import { Card } from "../../components/Card";
import { EmptyState } from "../../components/EmptyState";
import { StatusBadge } from "../../components/StatusBadge";
import { useToast } from "../../components/Toast";
import { useAsync } from "../../hooks/useAsync";
import type { AnalyticsSummary } from "../../types/admin";
import "./adminAnalytics.css";

const SECTION_META: Record<
  AnalyticsDetailSection,
  { label: string; description: string; value: keyof AnalyticsSummary; accent: string }
> = {
  users: {
    label: "Участники",
    description: "Люди, статусы и динамика базы",
    value: "total_users",
    accent: "var(--era-red)",
  },
  events: {
    label: "Мероприятия",
    description: "Все события ЭРА",
    value: "events",
    accent: "var(--era-gold-ink)",
  },
  projects: {
    label: "Проекты",
    description: "Инициативы и проектная воронка",
    value: "projects",
    accent: "var(--era-red-bright)",
  },
  contacts: {
    label: "Организации",
    description: "Партнёрская база",
    value: "contacts",
    accent: "var(--era-blue)",
  },
  goals: {
    label: "Цели",
    description: "Цели организации и направлений",
    value: "goals",
    accent: "var(--era-gold)",
  },
};

const STATUS_LABELS: Record<string, string> = {
  approved: "Одобрено",
  pending: "Ожидает",
  needs_info: "Нужны данные",
  rejected: "Отклонено",
  draft: "Черновик",
  published: "Опубликовано",
  registration_open: "Регистрация открыта",
  registration_closed: "Регистрация закрыта",
  active: "Активно",
  initial_review: "Первичная проверка",
  venue_review: "Согласование площадки",
  needs_revision: "Нужна доработка",
  in_progress: "В работе",
  completed: "Завершено",
  done: "Готово",
};

const RU_MONTHS_GENITIVE = [
  "января",
  "февраля",
  "марта",
  "апреля",
  "мая",
  "июня",
  "июля",
  "августа",
  "сентября",
  "октября",
  "ноября",
  "декабря",
] as const;

export function formatRussianDateRange(startIso: string, endIso: string): string {
  const parseYmd = (raw: string) => {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(raw.trim());
    if (!match) return null;
    return { year: Number(match[1]), month: Number(match[2]), day: Number(match[3]) };
  };
  const s = parseYmd(startIso);
  const e = parseYmd(endIso);
  if (!s || !e) return `${startIso} — ${endIso}`;
  const currentYear = new Date().getFullYear();
  const sMonth = RU_MONTHS_GENITIVE[s.month - 1] ?? String(s.month);
  const eMonth = RU_MONTHS_GENITIVE[e.month - 1] ?? String(e.month);
  if (s.year === e.year && s.month === e.month) {
    const yearSuffix = s.year !== currentYear ? ` ${s.year}` : "";
    return s.day === e.day ? `${s.day} ${sMonth}${yearSuffix}` : `${s.day}–${e.day} ${sMonth}${yearSuffix}`;
  }
  if (s.year === e.year) {
    const yearSuffix = s.year !== currentYear ? ` ${s.year}` : "";
    return `${s.day} ${sMonth} — ${e.day} ${eMonth}${yearSuffix}`;
  }
  return `${s.day} ${sMonth} ${s.year} — ${e.day} ${eMonth} ${e.year}`;
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function DetailView({ section, onBack }: { section: AnalyticsDetailSection; onBack: () => void }) {
  const state = useAsync(() => fetchAdminAnalyticsDetails(section), [section]);
  const meta = SECTION_META[section];
  const toast = useToast();
  const [downloading, setDownloading] = useState(false);

  const downloadTable = async () => {
    setDownloading(true);
    try {
      saveBlob(await downloadAnalyticsSectionTable(section), `ERA_${section}.xlsx`);
    } catch {
      toast.show("Не удалось собрать Excel-таблицу.", "error");
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.8rem" }}>
      <button type="button" onClick={onBack} style={{ alignSelf: "flex-start" }}>
        ← Аналитика
      </button>
      <Card gradient>
        <p style={{ margin: 0, opacity: 0.72, fontSize: "var(--era-text-xs)", fontWeight: 800, textTransform: "uppercase" }}>
          Раздел аналитики
        </p>
        <h2 style={{ margin: "0.2rem 0 0", fontSize: "var(--era-text-2xl)" }}>{meta.label}</h2>
        <p style={{ margin: "0.35rem 0 0", opacity: 0.84 }}>{meta.description}</p>
      </Card>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem" }}>
        <button type="button" disabled={downloading} onClick={() => void downloadTable()}>
          ↓ XLSX
        </button>
        <button type="button" onClick={onBack}>
          Обзор и PDF →
        </button>
      </div>
      {state.status === "loading" && <p style={{ color: "var(--era-text-muted)" }}>Загрузка…</p>}
      {state.status === "error" && <EmptyState text="Не удалось загрузить записи." />}
      {state.status === "ready" && (
        <>
          <Card style={{ padding: "0.75rem 0.9rem", background: "var(--era-surface-2)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "0.75rem" }}>
              <strong>Записей в системе</strong>
              <strong style={{ fontFamily: "var(--era-font-display)", fontSize: "1.6rem" }}>{state.data.total}</strong>
            </div>
          </Card>
          {state.data.items.length === 0 ? (
            <EmptyState text="Записей пока нет." />
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
              {state.data.items.map((item) => (
                <Card key={`${section}-${item.id}`} style={{ padding: "0.8rem 0.9rem" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: "0.75rem", alignItems: "flex-start" }}>
                    <div style={{ minWidth: 0 }}>
                      <strong style={{ display: "block", overflowWrap: "anywhere" }}>{item.title}</strong>
                      {item.subtitle && (
                        <span
                          style={{
                            display: "block",
                            marginTop: "0.25rem",
                            color: "var(--era-text-muted)",
                            fontSize: "0.78rem",
                            overflowWrap: "anywhere",
                          }}
                        >
                          {item.subtitle}
                        </span>
                      )}
                    </div>
                    {item.status && <StatusBadge label={STATUS_LABELS[item.status] ?? "Статус обновлён"} tone="neutral" />}
                  </div>
                </Card>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

type AnalyticsTab = "Обзор" | "Люди" | "Деятельность" | "Команда" | "Возможности" | "Отчёты";
export type AnalyticsAction = "people" | "applications" | "events" | "projects" | "tasks" | "offers";
const TABS: AnalyticsTab[] = ["Обзор", "Люди", "Деятельность", "Команда", "Возможности", "Отчёты"];
const DATA_LABELS: Record<string, string> = {
  valid: "Полный период",
  insufficient: "Частичное покрытие",
  unavailable: "Недоступен",
  stale: "Нужна проверка",
};

function categoryTab(category: string): AnalyticsTab {
  if (/Люди|Вовлечённость/.test(category)) return "Люди";
  if (/События|Проекты|Исполнение/.test(category)) return "Деятельность";
  if (/Рост|Карьер|Возможности|Партнёр|Экосистем/.test(category)) return "Возможности";
  return "Команда";
}

function dateLabel(value: string | null) {
  return value ? new Date(value).toLocaleString("ru-RU", { timeZone: "Asia/Yerevan" }) : "Ещё нет";
}

function shortTimeLabel(value: string | null) {
  if (!value) return "только что";
  return new Date(value).toLocaleString("ru-RU", {
    timeZone: "Asia/Yerevan",
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function DailyChart({ title, days }: { title: string; days: TelegramAnalyticsSource["daily"] }) {
  const max = Math.max(1, ...days.map((day) => day.value ?? day.observed));
  return (
    <figure className="analytics-chart">
      <figcaption>{title}</figcaption>
      <svg viewBox="0 0 360 110" role="img" aria-label={`${title}. Максимум ${max}. Данные по дням доступны ниже.`}>
        <text x="0" y="12" className="analytics-axis">
          {max}
        </text>
        <text x="0" y="92" className="analytics-axis">
          0
        </text>
        <line x1="25" y1="90" x2="357" y2="90" stroke="currentColor" opacity=".25" />
        {days.map((day, i) => {
          const value = day.value ?? day.observed;
          const width = 330 / Math.max(days.length, 1);
          return (
            <rect
              key={day.date}
              x={26 + i * width}
              y={90 - (value / max) * 70}
              width={Math.max(0.4, width - 1)}
              height={(value / max) * 70}
              fill="var(--era-primary, #bc2184)"
              opacity={day.value === null ? 0.35 : 0.9}
            >
              <title>
                {day.date}: {value}
                {day.value === null ? " учтено, покрытие неполное" : ""}
              </title>
            </rect>
          );
        })}
      </svg>
      <div className="analytics-chart-dates">
        <span>{days[0]?.date}</span>
        <span>{days[days.length - 1]?.date}</span>
      </div>
      <details>
        <summary>Числа по дням</summary>
        <dl className="analytics-daily-values">
          {days.map((day) => (
            <div key={day.date}>
              <dt>{day.date}</dt>
              <dd>{day.value ?? `${day.observed} учтено · частично`}</dd>
            </div>
          ))}
        </dl>
      </details>
    </figure>
  );
}

function SourceCard({ source, compare }: { source: TelegramAnalyticsSource; compare: boolean }) {
  return (
    <Card style={{ padding: "0.9rem" }}>
      <div className="analytics-source-title">
        <h3>{source.label}</h3>
        <span className={`analytics-state analytics-state-${source.data_state}`}>
          {DATA_LABELS[source.data_state] ?? "Нет данных"}
        </span>
      </div>
      <strong className="analytics-number">
        {source.started_at || source.observed_value > 0 ? source.observed_value : "—"}
      </strong>
      <p style={{ margin: "0 0 0.25rem", color: "var(--era-text-muted)" }}>
        {source.value === null ? "Фактически учтено за период · история неполная" : "За выбранный период"}
      </p>
      {compare && source.delta !== null && (
        <p className="analytics-kpi-delta">
          {source.delta > 0 ? "+" : ""}
          {source.delta} к предыдущему периоду ({source.previous_value})
        </p>
      )}
      {source.rolling_counts && source.rolling_counts.length > 0 && (
        <div className="analytics-rolling">
          {source.rolling_counts.map((item) => (
            <div
              className={`analytics-rolling-item${item.complete ? "" : " analytics-rolling-item-partial"}`}
              key={item.days}
              title={item.complete ? undefined : "История за это окно собрана не полностью: цифра может быть занижена"}
            >
              <strong>{item.observed}</strong>
              <small>
                {item.days} дней{item.complete ? "" : " · неполно"}
              </small>
            </div>
          ))}
        </div>
      )}
      <details>
        <summary>Источник и покрытие</summary>
        <p>
          Подключение: {source.connection_status === "collecting" ? "сбор включён" : "требует проверки"} · последнее
          поступление: {dateLabel(source.last_event_at)}.
        </p>
        <p>
          Сбор начат: {dateLabel(source.started_at)}. Непрерывное покрытие: {dateLabel(source.coverage_since)}.
        </p>
        <p>
          Учтено с начала сбора: {source.total_observed}. Проверка прав: {dateLabel(source.checked_at)}.
        </p>
        {source.explanation && <p>{source.explanation}</p>}
        {source.history_note && <p>{source.history_note}</p>}
      </details>
      <details>
        <summary>Динамика по дням</summary>
        <DailyChart title={`${source.label} · по дням`} days={source.daily} />
      </details>
    </Card>
  );
}

export function AdminDashboardScreen({ onAction }: { onAction?: (action: AnalyticsAction) => void }) {
  const [tab, setTab] = useState<AnalyticsTab>("Обзор");
  const [period, setPeriod] = useState("month");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [compare, setCompare] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState<"pdf" | "xlsx" | "sources" | "send-pdf" | "send-xlsx" | null>(null);
  const deliveryRequest = useRef<{ signature: string; key: string } | null>(null);
  const sendingReport = useRef(false);
  const [selectedSection, setSelectedSection] = useState<AnalyticsDetailSection | null>(null);
  const toast = useToast();

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") setRefresh((value) => value + 1);
    }, 30000);
    return () => window.clearInterval(timer);
  }, []);

  const today = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Yerevan",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  const [year, month] = today.split("-").map(Number);
  const calendarStart =
    period === "last_month" ? new Date(Date.UTC(year, month - 2, 1)).toISOString().slice(0, 10) : `${today.slice(0, 7)}-01`;
  const calendarEnd =
    period === "last_month" ? new Date(Date.UTC(year, month - 1, 0)).toISOString().slice(0, 10) : today;
  const calendarPeriod = period === "month" || period === "last_month";
  const validDates = period !== "custom" || Boolean(start && end && start <= end);

  const snapshot = useAsync(() => {
    if (!validDates) return Promise.resolve(null);
    return fetchAnalyticsV2(
      period === "custom" || calendarPeriod ? 30 : Number(period),
      calendarPeriod ? calendarStart : period === "custom" ? start : undefined,
      calendarPeriod ? calendarEnd : period === "custom" ? end : undefined,
    );
  }, [period, start, end, refresh]);
  const health = useAsync(() => fetchOrganizationHealth(), []);
  const efficiency = useAsync(() => fetchEraEfficiency(), []);
  const analytics = useAsync(() => fetchAdminAnalyticsSummary(), []);
  const media = useAsync(() => fetchMediaAnalytics(), []);
  const reports = useAsync(() => fetchAnalyticsReports(), [refresh]);

  const requestKey = `${period}/${start}/${end}`;
  const previousSnapshot = useRef<{ key: string; data: AnalyticsV2Snapshot | null } | null>(null);
  useEffect(() => {
    // useAsync memoizes result identity; do not list requestKey here or a period
    // click would re-label the previous ready payload under the new key.
    if (snapshot.status === "ready") previousSnapshot.current = { key: requestKey, data: snapshot.data };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [snapshot]);

  const data =
    snapshot.status === "ready"
      ? snapshot.data
      : snapshot.status === "loading" && previousSnapshot.current?.key === requestKey
        ? previousSnapshot.current.data
        : null;

  const metricGroups = new Map<string, HealthMetric[]>();
  if (health.status === "ready") {
    for (const metric of health.data.metrics) {
      const values = metricGroups.get(metric.category) ?? [];
      values.push(metric);
      metricGroups.set(metric.category, values);
    }
  }

  const download = async (format: "pdf" | "xlsx") => {
    if (!data || busy) return;
    setBusy(format);
    try {
      const blob = await downloadFullAnalyticsReport("custom", data.start, data.end, format);
      saveBlob(blob, format === "xlsx" ? "ERA_full_report.xlsx" : `ERA_analytics_${data.start}_${data.end}.pdf`);
      toast.show("Отчёт сформирован.", "success");
      setRefresh((value) => value + 1);
    } catch {
      toast.show("Не удалось собрать отчёт. Попробуйте ещё раз.", "error");
    } finally {
      setBusy(null);
    }
  };

  const sendToChat = async (format: "pdf" | "xlsx") => {
    if (!data || busy || sendingReport.current) return;
    const signature = `${format}:${data.start}:${data.end}`;
    if (deliveryRequest.current?.signature !== signature) {
      deliveryRequest.current = { signature, key: crypto.randomUUID() };
    }
    sendingReport.current = true;
    setBusy(format === "pdf" ? "send-pdf" : "send-xlsx");
    try {
      await sendAnalyticsReportToChat(format, data.start, data.end, deliveryRequest.current.key);
      deliveryRequest.current = null;
      toast.show("Отчёт отправлен в личный чат с ботом ЭРА.", "success");
      setRefresh((value) => value + 1);
    } catch {
      toast.show("Не удалось подтвердить отправку. Проверьте чат с ботом перед повторной попыткой.", "error");
    } finally {
      sendingReport.current = false;
      setBusy(null);
    }
  };

  const checkSources = async () => {
    setBusy("sources");
    try {
      await checkAnalyticsSources();
      setRefresh((value) => value + 1);
    } catch {
      toast.show("Не удалось проверить источники Telegram.", "error");
    } finally {
      setBusy(null);
    }
  };

  if (selectedSection) return <DetailView section={selectedSection} onBack={() => setSelectedSection(null)} />;

  const visibleKpis = data
    ? data.metrics.filter(
        (metric) =>
          tab === "Обзор" ||
          (tab === "Деятельность"
            ? ["events", "projects", "tasks"].includes(metric.id)
            : !["events", "projects", "tasks"].includes(metric.id)),
      )
    : [];

  const humanPeriod = data ? formatRussianDateRange(data.start, data.end) : null;

  return (
    <div className="era-analytics analytics-v2">
      <header>
        <p className="era-analytics-eyebrow">ЭРА · УПРАВЛЕНИЕ</p>
        <h2>ЭРА одним взглядом</h2>
      </header>

      <section className="analytics-toolbar" aria-label="Период и отчёты">
        <label htmlFor="analytics-report-period">
          Период отчёта
          <select id="analytics-report-period" value={period} onChange={(e) => setPeriod(e.target.value)}>
            <option value="month">Этот месяц</option>
            <option value="last_month">Прошлый месяц</option>
            <option value="7">7 дней</option>
            <option value="30">30 дней</option>
            <option value="90">90 дней</option>
            <option value="custom">Свои даты</option>
          </select>
        </label>
        {period === "custom" && (
          <div className="era-analytics-dates">
            <label>
              С даты
              <input
                aria-label="Начало периода"
                type="date"
                max={end || undefined}
                value={start}
                onChange={(e) => setStart(e.target.value)}
              />
            </label>
            <label>
              По дату
              <input
                aria-label="Конец периода"
                type="date"
                min={start || undefined}
                value={end}
                onChange={(e) => setEnd(e.target.value)}
              />
            </label>
          </div>
        )}
        <label className="analytics-compare">
          <input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} />
          Сравнить с прошлым периодом
        </label>
        <div className="era-analytics-export-actions">
          <button
            type="button"
            className="era-btn-primary"
            disabled={!validDates || !data || busy !== null}
            onClick={() => void sendToChat("pdf")}
          >
            {busy === "send-pdf" ? "Отправляем PDF…" : "PDF в чат с ботом"}
          </button>
          <button
            type="button"
            disabled={!validDates || !data || busy !== null}
            onClick={() => void sendToChat("xlsx")}
          >
            {busy === "send-xlsx" ? "Отправляем Excel…" : "Excel в чат с ботом"}
          </button>
          <button
            type="button"
            aria-label={busy === "pdf" ? undefined : "↓ Скачать отчёт PDF"}
            disabled={!validDates || !data || busy !== null}
            onClick={() => void download("pdf")}
          >
            {busy === "pdf" ? "Готовим PDF…" : "↓ Скачать PDF"}
          </button>
          <button
            type="button"
            disabled={!data || busy !== null}
            onClick={() => void download("xlsx")}
          >
            {busy === "xlsx" ? "Готовим Excel…" : "↓ Скачать Excel"}
          </button>
        </div>
        {!validDates && <p role="status">Укажите начало и конец периода по порядку.</p>}
        {data && (
          <small>
            {humanPeriod} · обновлено {shortTimeLabel(data.updated_at)}
          </small>
        )}
      </section>

      <div className="analytics-tabs" role="tablist" aria-label="Разделы аналитики">
        {TABS.map((name) => (
          <button
            key={name}
            type="button"
            role="tab"
            aria-selected={tab === name}
            aria-controls="analytics-tab-panel"
            tabIndex={tab === name ? 0 : -1}
            onKeyDown={(event) => {
              if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
                event.preventDefault();
                const index =
                  event.key === "Home"
                    ? 0
                    : event.key === "End"
                      ? TABS.length - 1
                      : (TABS.indexOf(name) + (event.key === "ArrowRight" ? 1 : -1) + TABS.length) % TABS.length;
                setTab(TABS[index]);
                (event.currentTarget.parentElement?.children[index] as HTMLButtonElement)?.focus();
              }
            }}
            onClick={() => setTab(name)}
          >
            {name}
          </button>
        ))}
      </div>

      <section id="analytics-tab-panel" role="tabpanel" aria-label={tab}>
        {snapshot.status === "loading" && <p role="status">Обновляем показатели…</p>}
        {snapshot.status === "error" && (
          <EmptyState text="Не удалось получить данные за период. Значения не подменяются нулями." />
        )}

        {(tab === "Обзор" || tab === "Люди" || tab === "Деятельность") && data && (
          <section>
            <div className="analytics-section-head">
              <h3>Главное</h3>
              {humanPeriod && <small>{humanPeriod}</small>}
            </div>
            <div className="analytics-kpis">
              {visibleKpis.map((metric) => (
                <Card key={metric.id} className="analytics-kpi-card">
                  <div>
                    <strong className="analytics-number">{metric.value ?? "Нет данных"}</strong>
                    <h4 className="analytics-kpi-label">{metric.label}</h4>
                  </div>
                  {compare && metric.delta !== null && (
                    <p className="analytics-kpi-delta">
                      {metric.delta > 0 ? "+" : ""}
                      {metric.delta} · ранее {metric.previous_value}
                    </p>
                  )}
                </Card>
              ))}
            </div>
            {visibleKpis.length > 0 && (
              <details className="analytics-metric-group">
                <summary>Как считаются показатели</summary>
                {visibleKpis.map((metric) => (
                  <div className="analytics-metric" key={metric.id}>
                    <strong>{metric.label}</strong>
                    <span>{metric.value ?? "Нет данных"}</span>
                    <small>
                      {metric.explanation}
                      {metric.denominator !== null ? ` База: ${metric.denominator} чел.` : ""}
                    </small>
                  </div>
                ))}
              </details>
            )}
          </section>
        )}

        {tab === "Обзор" && data && (
          <div className="analytics-overview-block">
            <div className="analytics-sources" style={{ margin: 0 }}>
              {data.sources.map((source) => (
                <SourceCard source={source} key={source.id} compare={compare} />
              ))}
            </div>
            <button
              type="button"
              className="analytics-subtle-action"
              disabled={busy !== null}
              onClick={() => void checkSources()}
            >
              {busy === "sources" ? "Проверяем…" : "Проверить права и подключение Telegram"}
            </button>
          </div>
        )}

        {tab === "Обзор" && health.status === "ready" && (
          <div className="analytics-overview-block">
            <Card style={{ padding: "0.9rem" }}>
              <div className="analytics-source-title">
                <h3>Опросный пульс</h3>
                <span className="analytics-state">Охват {health.data.pulse_coverage}%</span>
              </div>
              <strong className="analytics-number">
                {health.data.pulse_suppressed || health.data.pulse === null
                  ? "Недостаточно данных"
                  : `${health.data.pulse}/100`}
              </strong>
              <p style={{ margin: "0 0 0.25rem", color: "var(--era-text-muted)" }}>
                Ответили {health.data.pulse_sample_size} человек
              </p>
              <details>
                <summary>Методика и ограничения</summary>
                <p>
                  {health.data.pulse_coverage < 30
                    ? "Низкий охват: результат не представляет всё сообщество."
                    : "Показатель отражает ответы доступной выборки."}
                </p>
                <p>
                  {health.data.period_label}. При выборке меньше 5 человек агрегат скрыт.
                </p>
                <p>{health.data.data_note}</p>
              </details>
            </Card>

            {health.data.risks.length > 0 && (
              <Card style={{ padding: "0.9rem" }}>
                <h3>Требует внимания</h3>
                <ul style={{ margin: "0.25rem 0 0", paddingLeft: "1.1rem" }}>
                  {health.data.risks.map((risk) => (
                    <li key={risk}>{risk}</li>
                  ))}
                </ul>
              </Card>
            )}
          </div>
        )}

        {tab === "Обзор" && onAction && (
          <section style={{ marginTop: "0.85rem" }}>
            <h3>Быстрые действия</h3>
            <div className="analytics-actions">
              {(
                [
                  ["tasks", "Открыть задания"],
                  ["events", "Открыть мероприятия"],
                  ["projects", "Открыть проекты"],
                  ["applications", "Рассмотреть заявки"],
                ] as const
              ).map(([action, label]) => (
                <button key={action} type="button" onClick={() => onAction(action)}>
                  {label} →
                </button>
              ))}
            </div>
          </section>
        )}

        {tab === "Обзор" && efficiency.status === "ready" && efficiency.data.recommendations.length > 0 && (
          <details className="analytics-metric-group" style={{ marginTop: "0.85rem" }}>
            <summary>Что делать дальше ({efficiency.data.recommendations.length})</summary>
            {efficiency.data.recommendations.map((item) => (
              <div className="analytics-metric" key={item.title}>
                <strong>{item.title}</strong>
                <span>{item.priority === "high" ? "Важно" : "План"}</span>
                <small>
                  {item.reason} {item.action}
                </small>
              </div>
            ))}
          </details>
        )}

        {tab !== "Обзор" && tab !== "Отчёты" && (
          <section style={{ marginTop: "0.85rem" }}>
            <h3>Все показатели</h3>
            <p className="analytics-note">
              Периоды 7/30/90 дней и текущие срезы указаны в названиях и пояснениях.
            </p>
            {Array.from(metricGroups)
              .filter(([category]) => categoryTab(category) === tab)
              .map(([category, metrics]) => (
                <details key={category} className="analytics-metric-group">
                  <summary>
                    {category} · {metrics.length} показателей
                  </summary>
                  {metrics.map((metric) => (
                    <div className="analytics-metric" key={metric.key}>
                      <strong>{metric.label}</strong>
                      <span>
                        {metric.value === null || metric.data_state === "unavailable" ? "Нет данных" : metric.display}
                      </span>
                      <small>
                        {metric.period} · {metric.note}
                      </small>
                      {metric.denominator !== undefined && metric.denominator !== null && (
                        <small>
                          {metric.unit === "rating"
                            ? `Отзывов: ${metric.denominator}`
                            : `Числитель: ${metric.numerator ?? "—"}; знаменатель: ${metric.denominator}`}
                        </small>
                      )}
                    </div>
                  ))}
                </details>
              ))}
          </section>
        )}

        {tab === "Люди" && data && (
          <Card style={{ marginTop: "0.85rem", padding: "0.9rem" }}>
            <h3>Приток по подтверждённым одобрениям</h3>
            <p style={{ color: "var(--era-text-muted)" }}>
              Первые одобрения среди текущего состава. Старые записи без аудита не восстановлены.
            </p>
            <DailyChart title="Новые участники по дням" days={data.member_growth} />
          </Card>
        )}

        {tab === "Команда" && media.status === "ready" && (
          <Card style={{ marginTop: "0.85rem", padding: "0.9rem" }}>
            <h3>Контент-план и задачи медиа</h3>
            <p>Опубликовано по контент-плану: {media.data.published}.</p>
            <p>
              Выполнено задач: {media.data.tasks_completed} из {media.data.tasks_created}.
            </p>
            <p>
              Вышло вовремя: {media.data.on_time_rate === null ? "Нет публикаций со сроком" : `${media.data.on_time_rate}%`}.
            </p>
          </Card>
        )}

        {tab === "Команда" && efficiency.status === "ready" && (
          <details className="analytics-metric-group">
            <summary>Условный операционный индекс · методика</summary>
            <p>Это индекс действий, зафиксированных в платформе, а не объективная оценка организации.</p>
            <p>
              Вовлечённость — 45%, выпуск — 35%, отзывы — 20%. Целевые ориентиры: 4 события и 2 проекта в месяц.
            </p>
            <p>
              {data?.metrics.find((item) => item.id === "roster")?.value
                ? `${efficiency.data.score}/100`
                : "Нет базы для расчёта"}
              . {efficiency.data.period_label}
            </p>
            <p>{efficiency.data.data_note}</p>
          </details>
        )}

        {analytics.status === "ready" && tab !== "Обзор" && tab !== "Люди" && (
          <section style={{ marginTop: "0.85rem" }}>
            <h3>{tab === "Отчёты" ? "Выгрузки по разделам" : "Открыть записи"}</h3>
            <div className="analytics-actions">
              {(Object.keys(SECTION_META) as AnalyticsDetailSection[])
                .filter(
                  (key) =>
                    key !== "users" &&
                    (tab === "Отчёты" ||
                      (tab === "Деятельность"
                        ? ["events", "projects"].includes(key)
                        : tab === "Возможности"
                          ? key === "contacts"
                          : key === "goals")),
                )
                .map((key) => (
                  <button key={key} type="button" onClick={() => setSelectedSection(key)}>
                    {SECTION_META[key].label} · {analytics.data[SECTION_META[key].value]} →
                  </button>
                ))}
            </div>
          </section>
        )}

        {tab === "Люди" && (
          <p className="analytics-note" style={{ marginTop: "0.65rem" }}>
            Только сводные числа. Персональные списки и анкеты не входят в аналитику и общий отчёт.
          </p>
        )}

        {tab === "Отчёты" && (
          <section style={{ marginTop: "0.85rem" }}>
            <h3>Журнал моих отчётов</h3>
            <p style={{ color: "var(--era-text-muted)" }}>
              PDF и Excel формируются кнопками выше с выбранными датами.
            </p>
            {reports.status === "ready" &&
              (reports.data.items.length ? (
                <ul>
                  {reports.data.items.map((item, i) => (
                    <li key={i}>
                      {dateLabel(item.generated_at)} · {item.format.toUpperCase()} · {formatRussianDateRange(item.start, item.end)}
                    </li>
                  ))}
                </ul>
              ) : (
                <p>Отчётов пока нет.</p>
              ))}
          </section>
        )}
      </section>
    </div>
  );
}
