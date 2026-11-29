import { useState } from "react";
import {
  fetchAnalyticsBlockItems,
  fetchAnalyticsBlocks,
  type AnalyticsBlockItemsResponse,
  type EnrichedBlockKey,
  type EnrichedPeriodKind,
  type RatioMetric,
} from "../../api/adminEnriched";
import { Card } from "../../components/Card";
import { EmptyState } from "../../components/EmptyState";
import { useAsync } from "../../hooks/useAsync";
import { AdminDashboardScreen, formatRussianDateRange } from "./AdminDashboardScreen";

function formatDelta(current: number, prev: number): string {
  const diff = current - prev;
  if (diff === 0) return "без изменений";
  return diff > 0 ? `+${diff} к прошлому` : `${diff} к прошлому`;
}

function formatRatio(r: RatioMetric): string {
  if (r.status === "no_data" || r.denominator === 0) return "Нет данных (0/0)";
  if (r.status === "incomplete_period") return `${r.numerator}/${r.denominator} · неполный период`;
  return `${r.percent}% (${r.numerator}/${r.denominator})`;
}

export function AdminAnalyticsHubScreen({
  onAction,
}: {
  onAction: (action: "people" | "applications" | "events" | "projects" | "tasks" | "offers") => void;
}) {
  const [period, setPeriod] = useState<EnrichedPeriodKind>("7d");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [openBlock, setOpenBlock] = useState<EnrichedBlockKey | null>(null);
  const [drillItems, setDrillItems] = useState<AnalyticsBlockItemsResponse | null>(null);
  const [drillLoading, setDrillLoading] = useState(false);

  const canLoad = period !== "custom" || (Boolean(startDate) && Boolean(endDate));
  const state = useAsync(
    () => (canLoad ? fetchAnalyticsBlocks(period, startDate || undefined, endDate || undefined) : Promise.resolve(null)),
    [period, startDate, endDate],
  );

  const toggleBlock = async (block: EnrichedBlockKey) => {
    if (openBlock === block) {
      setOpenBlock(null);
      setDrillItems(null);
      return;
    }
    setOpenBlock(block);
    setDrillLoading(true);
    try {
      const data = await fetchAnalyticsBlockItems(block, period, 0, 20, startDate || undefined, endDate || undefined);
      setDrillItems(data);
    } catch {
      setDrillItems(null);
    } finally {
      setDrillLoading(false);
    }
  };

  const loadMore = async () => {
    if (!openBlock || !drillItems?.has_more) return;
    setDrillLoading(true);
    try {
      const next = await fetchAnalyticsBlockItems(
        openBlock,
        period,
        drillItems.offset + drillItems.items.length,
        20,
        startDate || undefined,
        endDate || undefined,
      );
      setDrillItems({
        ...next,
        items: [...drillItems.items, ...next.items],
      });
    } finally {
      setDrillLoading(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1rem", minWidth: 0 }}>
      <div>
        <h1 style={{ margin: 0, fontSize: "var(--era-text-2xl)" }}>Аналитика</h1>
        <p style={{ margin: "0.3rem 0 0", color: "var(--era-text-muted)", fontSize: "0.85rem" }}>
          Границы периодов — по Еревану. Нажмите на блок, чтобы увидеть детали и исходные записи.
        </p>
      </div>

      <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }} role="group" aria-label="Период аналитики">
        {([["7d", "7 дней"], ["30d", "30 дней"], ["custom", "Свой период"]] as const).map(([value, label]) => (
          <button
            key={value}
            type="button"
            className={period === value ? "era-btn-primary" : undefined}
            aria-pressed={period === value}
            style={{
              borderRadius: "var(--era-radius-pill)",
              minHeight: "40px",
              padding: "0.45rem 0.9rem",
              fontSize: "0.82rem",
            }}
            onClick={() => {
              setPeriod(value);
              setOpenBlock(null);
              setDrillItems(null);
            }}
          >
            {label}
          </button>
        ))}
      </div>

      {period === "custom" && (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem" }}>
          <label style={{ minWidth: 0 }}>
            С
            <input type="date" style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </label>
          <label style={{ minWidth: 0 }}>
            По
            <input type="date" style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} value={endDate} onChange={(e) => setEndDate(e.target.value)} />
          </label>
        </div>
      )}

      {state.status === "loading" && <EmptyState text="Считаем показатели за период…" />}
      {state.status === "error" && <EmptyState text="Не удалось загрузить аналитику за период." />}

      {state.status === "ready" && state.data && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <p style={{ margin: 0, fontSize: "0.78rem", color: "var(--era-text-muted)" }}>
            Период: {formatRussianDateRange(state.data.period.start_date, state.data.period.end_date)} (Ереван)
            {state.data.period.incomplete_period ? " · неполный текущий день" : ""}
          </p>

          {/* 1. Сообщество */}
          <Card>
            <button type="button" onClick={() => void toggleBlock("community")} style={{ width: "100%", textAlign: "left", background: "transparent", border: 0, padding: 0, color: "inherit", cursor: "pointer" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>Сообщество</strong>
                <span>{openBlock === "community" ? "▲" : "▼"}</span>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem", marginTop: "0.5rem", fontSize: "0.85rem" }}>
                <div>Вступления: <strong>{state.data.community.confirmed_joins}</strong> ({formatDelta(state.data.community.confirmed_joins, state.data.community.confirmed_joins_prev)})</div>
                <div>Активные: <strong>{state.data.community.active_users}</strong> ({formatDelta(state.data.community.active_users, state.data.community.active_users_prev)})</div>
                <div>Запуски бота: <strong>{state.data.community.bot_starts}</strong></div>
                <div>Впервые / повторно: <strong>{state.data.community.first_time_active} / {state.data.community.repeat_active}</strong></div>
              </div>
            </button>
            {openBlock === "community" && (
              <div style={{ marginTop: "0.75rem", paddingTop: "0.75rem", borderTop: "1px solid var(--era-border)", fontSize: "0.84rem" }}>
                <p style={{ margin: "0 0 0.4rem", color: "var(--era-text-muted)" }}>{state.data.community.definition}</p>
                <p style={{ margin: "0 0 0.5rem" }}>Новички с первой задачей за 14 дн.: <strong>{formatRatio(state.data.community.newcomers_first_task_14d)}</strong></p>
                {drillLoading && <p style={{ margin: 0 }}>Загружаем список…</p>}
                {drillItems?.block === "community" && drillItems.items.map((item) => (
                  <p key={item.id} style={{ margin: "0.2rem 0" }}>• {item.title} ({item.status})</p>
                ))}
                {drillItems?.block === "community" && drillItems.has_more && (
                  <button type="button" onClick={() => void loadMore()} style={{ marginTop: "0.4rem" }}>Загрузить ещё</button>
                )}
              </div>
            )}
          </Card>

          {/* 2. Мероприятия */}
          <Card>
            <button type="button" onClick={() => void toggleBlock("events")} style={{ width: "100%", textAlign: "left", background: "transparent", border: 0, padding: 0, color: "inherit", cursor: "pointer" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>Мероприятия</strong>
                <span>{openBlock === "events" ? "▲" : "▼"}</span>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem", marginTop: "0.5rem", fontSize: "0.85rem" }}>
                <div>Регистрации: <strong>{state.data.events.registrations}</strong> ({formatDelta(state.data.events.registrations, state.data.events.registrations_prev)})</div>
                <div>Отмены: <strong>{state.data.events.cancellations}</strong></div>
                <div>Посещения: <strong>{state.data.events.confirmed_attendances}</strong></div>
                <div>Явка: <strong>{formatRatio(state.data.events.attendance_rate)}</strong></div>
              </div>
            </button>
            {openBlock === "events" && (
              <div style={{ marginTop: "0.75rem", paddingTop: "0.75rem", borderTop: "1px solid var(--era-border)", fontSize: "0.84rem" }}>
                {state.data.events.events.length === 0 ? (
                  <p style={{ margin: 0, color: "var(--era-text-muted)" }}>Мероприятий в этом периоде нет.</p>
                ) : (
                  state.data.events.events.map((ev) => (
                    <p key={ev.event_id} style={{ margin: "0.25rem 0" }}>
                      • {ev.event_date} · <strong>{ev.title}</strong> — записей {ev.registered}, явка {formatRatio(ev.attendance_rate)}
                    </p>
                  ))
                )}
                <button type="button" onClick={() => onAction("events")} style={{ marginTop: "0.5rem" }}>Открыть события и Excel →</button>
              </div>
            )}
          </Card>

          {/* 3. Задания и лидеры */}
          <Card>
            <button type="button" onClick={() => void toggleBlock("tasks_leaders")} style={{ width: "100%", textAlign: "left", background: "transparent", border: 0, padding: 0, color: "inherit", cursor: "pointer" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>Задания и лидеры</strong>
                <span>{openBlock === "tasks_leaders" ? "▲" : "▼"}</span>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem", marginTop: "0.5rem", fontSize: "0.85rem" }}>
                <div>Выдано / взяли: <strong>{state.data.tasks_leaders.issued} / {state.data.tasks_leaders.claimed}</strong></div>
                <div>Сдали / приняли: <strong>{state.data.tasks_leaders.submitted} / {state.data.tasks_leaders.accepted}</strong></div>
                <div>Вовремя: <strong>{formatRatio(state.data.tasks_leaders.on_time_rate)}</strong></div>
                <div>Активных лидеров: <strong>{state.data.tasks_leaders.leaders_active_count}</strong></div>
              </div>
            </button>
            {openBlock === "tasks_leaders" && (
              <div style={{ marginTop: "0.75rem", paddingTop: "0.75rem", borderTop: "1px solid var(--era-border)", fontSize: "0.84rem" }}>
                <p style={{ margin: "0 0 0.35rem" }}>
                  Ещё не сдали: <strong>{state.data.tasks_leaders.not_submitted}</strong> · Ждут проверки: <strong>{state.data.tasks_leaders.awaiting_review}</strong> · Нужен ответственный: <strong>{state.data.tasks_leaders.missing_responsible}</strong>
                </p>
                <p style={{ margin: "0 0 0.4rem" }}>
                  Среднее ожидание проверки: <strong>{state.data.tasks_leaders.avg_review_wait_hours !== null ? `${state.data.tasks_leaders.avg_review_wait_hours} ч` : "Нет данных"}</strong>
                </p>
                {state.data.tasks_leaders.by_direction.map((d) => (
                  <p key={String(d.direction_id)} style={{ margin: "0.15rem 0" }}>• {d.name}: {d.count}</p>
                ))}
                <button type="button" onClick={() => onAction("tasks")} style={{ marginTop: "0.5rem" }}>Открыть задачи →</button>
              </div>
            )}
          </Card>

          {/* 4. Рассылки */}
          <Card>
            <button type="button" onClick={() => void toggleBlock("broadcasts")} style={{ width: "100%", textAlign: "left", background: "transparent", border: 0, padding: 0, color: "inherit", cursor: "pointer" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>Рассылки</strong>
                <span>{openBlock === "broadcasts" ? "▲" : "▼"}</span>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem", marginTop: "0.5rem", fontSize: "0.85rem" }}>
                <div>Кампаний: <strong>{state.data.broadcasts.campaigns_count}</strong> ({formatDelta(state.data.broadcasts.campaigns_count, state.data.broadcasts.campaigns_count_prev)})</div>
                <div>Аудитория: <strong>{state.data.broadcasts.total_audience}</strong></div>
                <div>Доставлено: <strong>{state.data.broadcasts.total_sent}</strong></div>
                <div>Ошибки: <strong>{state.data.broadcasts.total_errors}</strong></div>
              </div>
            </button>
            {openBlock === "broadcasts" && (
              <div style={{ marginTop: "0.75rem", paddingTop: "0.75rem", borderTop: "1px solid var(--era-border)", fontSize: "0.84rem" }}>
                {state.data.broadcasts.campaigns.length === 0 ? (
                  <p style={{ margin: 0, color: "var(--era-text-muted)" }}>Рассылок за выбранный период нет.</p>
                ) : (
                  state.data.broadcasts.campaigns.map((c) => (
                    <p key={c.id} style={{ margin: "0.2rem 0" }}>
                      • #{c.id} {c.title}: аудитория {c.audience}, отправлено {c.sent}, ошибок {c.errors}, подтверждений {c.acks}
                    </p>
                  ))
                )}
              </div>
            )}
          </Card>
        </div>
      )}

      {/* Preserve ALL existing analytics (v2, organization health, efficiency, PDF/Excel exports) untouched */}
      <details open>
        <summary style={{ fontWeight: 700, cursor: "pointer" }}>Подробная аналитика ЭРА и отчёты (PDF / Excel)</summary>
        <div style={{ marginTop: "0.75rem" }}>
          <AdminDashboardScreen onAction={onAction} />
        </div>
      </details>
    </div>
  );
}
