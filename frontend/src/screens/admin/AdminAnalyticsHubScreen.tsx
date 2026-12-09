import { useState, type ReactNode } from "react";
import {
  fetchAnalyticsBlockItems,
  fetchAnalyticsBlocks,
  type AnalyticsBlockItemsResponse,
  type EnrichedBlockKey,
  type EnrichedPeriodKind,
  type RatioMetric,
} from "../../api/adminEnriched";
import { AdminSubHeader } from "../../components/AdminSection";
import { EmptyState } from "../../components/EmptyState";
import { useAsync } from "../../hooks/useAsync";
import { formatCalendarDate, statusLabel } from "./adminFormat";
import { AdminDashboardScreen, formatRussianDateRange } from "./AdminDashboardScreen";

export type AnalyticsHubAction = "people" | "applications" | "events" | "projects" | "tasks" | "offers";

function formatDelta(current: number, prev: number): string {
  const diff = current - prev;
  if (diff === 0) return "без изменений";
  return diff > 0 ? `+${diff} к прошлому периоду` : `${diff} к прошлому периоду`;
}

function ratioValue(r: RatioMetric): string {
  if (r.status === "no_data" || r.denominator === 0) return "—";
  if (r.status === "incomplete_period" || r.percent === null) return `${r.numerator} из ${r.denominator}`;
  return `${r.percent}%`;
}

function ratioNote(r: RatioMetric): string {
  if (r.status === "no_data" || r.denominator === 0) return "Нет данных";
  if (r.status === "incomplete_period") return "Период ещё идёт";
  return `${r.numerator} из ${r.denominator}`;
}

function Stat({ value, label, note }: { value: ReactNode; label: string; note?: string }) {
  return (
    <div className="era-admin-stat">
      <span className="era-admin-stat-value">{value}</span>
      <span className="era-admin-stat-label">{label}</span>
      {note && <span className="era-admin-stat-note">{note}</span>}
    </div>
  );
}

function Block({
  title,
  open,
  onToggle,
  stats,
  children,
}: {
  title: string;
  open: boolean;
  onToggle: () => void;
  stats: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="era-admin-block" aria-label={title}>
      <button type="button" className="era-admin-block-toggle" aria-expanded={open} onClick={onToggle}>
        <span>{title}</span>
        <span aria-hidden="true">{open ? "▲" : "▼"}</span>
      </button>
      <div className="era-admin-stat-grid">{stats}</div>
      {open && <div className="era-admin-block-detail">{children}</div>}
    </section>
  );
}

export function AdminAnalyticsHubScreen({ onAction }: { onAction: (action: AnalyticsHubAction) => void }) {
  const [period, setPeriod] = useState<EnrichedPeriodKind>("7d");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [openBlock, setOpenBlock] = useState<EnrichedBlockKey | null>(null);
  const [drillItems, setDrillItems] = useState<AnalyticsBlockItemsResponse | null>(null);
  const [drillLoading, setDrillLoading] = useState(false);
  const [drillError, setDrillError] = useState(false);
  const [detailsOpen, setDetailsOpen] = useState(false);

  const canLoad = period !== "custom" || (Boolean(startDate) && Boolean(endDate));
  const state = useAsync(
    () => (canLoad ? fetchAnalyticsBlocks(period, startDate || undefined, endDate || undefined) : Promise.resolve(null)),
    [period, startDate, endDate],
  );

  const toggleBlock = async (block: EnrichedBlockKey) => {
    if (openBlock === block) {
      setOpenBlock(null);
      setDrillItems(null);
      setDrillError(false);
      return;
    }
    setOpenBlock(block);
    setDrillLoading(true);
    setDrillError(false);
    setDrillItems(null);
    try {
      const data = await fetchAnalyticsBlockItems(block, period, 0, 20, startDate || undefined, endDate || undefined);
      setDrillItems(data);
    } catch {
      setDrillItems(null);
      setDrillError(true);
    } finally {
      setDrillLoading(false);
    }
  };

  const loadMore = async () => {
    if (!openBlock || !drillItems?.has_more) return;
    setDrillLoading(true);
    setDrillError(false);
    try {
      const next = await fetchAnalyticsBlockItems(
        openBlock,
        period,
        drillItems.offset + drillItems.items.length,
        20,
        startDate || undefined,
        endDate || undefined,
      );
      setDrillItems({ ...next, items: [...drillItems.items, ...next.items] });
    } catch {
      setDrillError(true);
    } finally {
      setDrillLoading(false);
    }
  };

  const data = state.status === "ready" ? state.data : null;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1rem", minWidth: 0 }}>
      <AdminSubHeader title="За период" description="Нажмите на блок, чтобы увидеть детали и исходные записи." />

      <div className="era-admin-segment" role="group" aria-label="Период аналитики">
        {([["7d", "7 дней"], ["30d", "30 дней"], ["custom", "Свой период"]] as const).map(([value, label]) => (
          <button
            key={value}
            type="button"
            className={period === value ? "era-btn-primary" : undefined}
            aria-pressed={period === value}
            onClick={() => {
              setPeriod(value);
              setOpenBlock(null);
              setDrillItems(null);
              setDrillError(false);
            }}
          >
            {label}
          </button>
        ))}
      </div>

      {period === "custom" && (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem" }}>
          <label style={{ display: "grid", gap: "0.25rem", minWidth: 0, fontSize: "0.85rem", fontWeight: 700 }}>
            С
            <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </label>
          <label style={{ display: "grid", gap: "0.25rem", minWidth: 0, fontSize: "0.85rem", fontWeight: 700 }}>
            По
            <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
          </label>
        </div>
      )}

      {state.status === "loading" && <EmptyState text="Считаем показатели за период…" />}
      {state.status === "error" && <EmptyState text="Не удалось загрузить аналитику за период." />}

      {data && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
          <p style={{ margin: 0, fontSize: "0.82rem", color: "var(--era-text-muted)" }}>
            {formatRussianDateRange(data.period.start_date, data.period.end_date)}
            {data.period.incomplete_period ? " · текущий день ещё идёт" : ""}
          </p>

          <Block
            title="Сообщество"
            open={openBlock === "community"}
            onToggle={() => void toggleBlock("community")}
            stats={
              <>
                <Stat value={data.community.confirmed_joins} label="Вступления" note={formatDelta(data.community.confirmed_joins, data.community.confirmed_joins_prev)} />
                <Stat value={data.community.active_users} label="Активные" note={formatDelta(data.community.active_users, data.community.active_users_prev)} />
                <Stat value={data.community.bot_starts} label="Новые профили" note="Записи User за период" />
                <Stat value={data.community.first_time_active} label="Впервые активны" />
                <Stat value={data.community.repeat_active} label="Повторно активны" />
              </>
            }
          >
            <p style={{ color: "var(--era-text-muted)" }}>{data.community.definition}</p>
            <p>Новички с первой задачей за 14 дней: <strong>{ratioValue(data.community.newcomers_first_task_14d)}</strong> · {ratioNote(data.community.newcomers_first_task_14d)}</p>
            {drillLoading && <p>Загружаем список…</p>}
            {drillError && openBlock === "community" && <EmptyState text="Не удалось загрузить детали блока." />}
            {drillItems?.block === "community" && drillItems.items.map((item) => (
              <p key={item.id}>• {item.title} · {statusLabel(item.status)}</p>
            ))}
            {drillItems?.block === "community" && drillItems.has_more && (
              <button type="button" onClick={() => void loadMore()}>Загрузить ещё</button>
            )}
          </Block>

          <Block
            title="Мероприятия"
            open={openBlock === "events"}
            onToggle={() => void toggleBlock("events")}
            stats={
              <>
                <Stat value={data.events.registrations} label="Регистрации" note={formatDelta(data.events.registrations, data.events.registrations_prev)} />
                <Stat value={data.events.cancellations} label="Отмены" />
                <Stat value={data.events.confirmed_attendances} label="Посещения" note="Все подтверждённые за период" />
                <Stat value={ratioValue(data.events.attendance_rate)} label="Явка" note={ratioNote(data.events.attendance_rate)} />
              </>
            }
          >
            {data.events.events.length === 0 ? (
              <p style={{ color: "var(--era-text-muted)" }}>Мероприятий в этом периоде нет.</p>
            ) : (
              data.events.events.map((ev) => (
                <p key={ev.event_id}>
                  • {formatCalendarDate(ev.event_date)} · <strong>{ev.title}</strong> — записей {ev.registered}, явка {ratioValue(ev.attendance_rate)}
                </p>
              ))
            )}
            {drillError && openBlock === "events" && <EmptyState text="Не удалось загрузить детали блока." />}
            <button type="button" onClick={() => onAction("events")}>Открыть события →</button>
          </Block>

          <Block
            title="Задания и лидеры"
            open={openBlock === "tasks_leaders"}
            onToggle={() => void toggleBlock("tasks_leaders")}
            stats={
              <>
                <Stat value={data.tasks_leaders.issued} label="Выдано" note={formatDelta(data.tasks_leaders.issued, data.tasks_leaders.issued_prev)} />
                <Stat value={data.tasks_leaders.claimed} label="Взяли" />
                <Stat value={data.tasks_leaders.submitted} label="Сдали" />
                <Stat value={data.tasks_leaders.accepted} label="Приняли" />
                <Stat value={ratioValue(data.tasks_leaders.on_time_rate)} label="Вовремя" note={ratioNote(data.tasks_leaders.on_time_rate)} />
                <Stat value={data.tasks_leaders.leaders_active_count} label="Активных лидеров" />
              </>
            }
          >
            <p>
              Ещё не сдали: <strong>{data.tasks_leaders.not_submitted}</strong> · Ждут проверки: <strong>{data.tasks_leaders.awaiting_review}</strong> · Нужен ответственный: <strong>{data.tasks_leaders.missing_responsible}</strong>
            </p>
            <p>
              Среднее ожидание проверки: <strong>{data.tasks_leaders.avg_review_wait_hours !== null ? `${data.tasks_leaders.avg_review_wait_hours} ч` : "нет данных"}</strong>
            </p>
            {data.tasks_leaders.by_direction.map((d) => (
              <p key={String(d.direction_id)}>• {d.name}: {d.count}</p>
            ))}
            {drillError && openBlock === "tasks_leaders" && <EmptyState text="Не удалось загрузить детали блока." />}
            <button type="button" onClick={() => onAction("tasks")}>Открыть задачи →</button>
          </Block>

          <Block
            title="Рассылки"
            open={openBlock === "broadcasts"}
            onToggle={() => void toggleBlock("broadcasts")}
            stats={
              <>
                <Stat value={data.broadcasts.campaigns_count} label="Кампаний" note={formatDelta(data.broadcasts.campaigns_count, data.broadcasts.campaigns_count_prev)} />
                <Stat value={data.broadcasts.total_audience} label="Аудитория" />
                <Stat value={data.broadcasts.total_sent} label="Доставлено" />
                <Stat value={data.broadcasts.total_errors} label="Ошибки" />
              </>
            }
          >
            {data.broadcasts.campaigns.length === 0 ? (
              <p style={{ color: "var(--era-text-muted)" }}>Рассылок за выбранный период нет.</p>
            ) : (
              data.broadcasts.campaigns.map((c) => (
                <p key={c.id}>
                  • {c.title}: аудитория {c.audience}, отправлено {c.sent}, ошибок {c.errors}, подтверждений {c.acks}
                </p>
              ))
            )}
            {drillError && openBlock === "broadcasts" && <EmptyState text="Не удалось загрузить детали блока." />}
          </Block>
        </div>
      )}

      <details className="era-admin-block" onToggle={(event) => setDetailsOpen(event.currentTarget.open)}>
        <summary style={{ fontWeight: 800, cursor: "pointer", minHeight: 44, display: "flex", alignItems: "center" }}>
          Подробная аналитика и отчёты (PDF / Excel)
        </summary>
        <div style={{ marginTop: "0.75rem", minWidth: 0 }}>
          {detailsOpen && <AdminDashboardScreen />}
        </div>
      </details>
    </div>
  );
}
