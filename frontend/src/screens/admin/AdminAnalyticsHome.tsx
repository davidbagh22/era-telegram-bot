import type { DashboardData } from "../../types/admin";
import { ActionCell } from "../../components/ActionCell";
import { AdminGroup, AdminSectionHeader } from "../../components/AdminSection";
import { EmptyState } from "../../components/EmptyState";
import type { AsyncState } from "../../hooks/useAsync";
import type { AdminMetricKey } from "../../types/adminMetrics";
import { AdminAnalyticsHubScreen, type AnalyticsHubAction } from "./AdminAnalyticsHubScreen";
import { AdminAttentionCard, type AttentionKey } from "./AdminAttentionCard";

export function AdminAnalyticsHome({
  dashboard,
  onResolve,
  onOpenDecisions,
  onOpenMetric,
  onOpenApplications,
  onAction,
  onOpenMiniAppEditor,
  onOpenAllTools,
}: {
  dashboard: AsyncState<DashboardData>;
  onResolve: (key: AttentionKey) => void;
  onOpenDecisions: () => void;
  onOpenMetric: (metric: AdminMetricKey, total: number) => void;
  onOpenApplications: () => void;
  onAction: (action: AnalyticsHubAction) => void;
  onOpenMiniAppEditor: () => void;
  onOpenAllTools: () => void;
}) {
  const metrics = dashboard.status === "ready" ? dashboard.data.metrics : null;
  const roster = metrics ? (metrics.current_roster ?? metrics.users_total ?? 0) : 0;
  const activeBase = metrics ? (metrics.active_base ?? 0) : 0;
  const pending = metrics ? (metrics.users_pending ?? 0) : 0;
  const eventsLive = metrics ? (metrics.events_live ?? 0) : 0;
  const activeShare = roster > 0 ? Math.round((activeBase / roster) * 100) : 0;

  return (
    <div className="era-admin-hub">
      <AdminSectionHeader title="Аналитика" description="Что требует решения сейчас и как идут дела. Периоды — по Еревану." />

      <AdminAttentionCard
        metrics={metrics}
        loading={dashboard.status === "loading"}
        failed={dashboard.status === "error"}
        onResolve={onResolve}
        onOpenDecisions={onOpenDecisions}
      />

      <section aria-label="Сейчас" data-testid="admin-analytics-summary" className="era-admin-group">
        <h2>Сейчас</h2>
        {dashboard.status === "loading" && <EmptyState text="Считаем текущие показатели…" />}
        {dashboard.status === "error" && (
          <EmptyState text="Не удалось загрузить сводку. Значения не подменяются нулями." />
        )}
        {metrics && (
          <div className="era-admin-stat-grid">
            <button type="button" className="era-admin-stat" onClick={() => onOpenMetric("current_roster", roster)}>
              <span className="era-admin-stat-value">{roster}</span>
              <span className="era-admin-stat-label">Участники</span>
              <span className="era-admin-stat-note">Открыть состав →</span>
            </button>
            <button type="button" className="era-admin-stat" onClick={() => onOpenMetric("active_base", activeBase)}>
              <span className="era-admin-stat-value">{activeBase}</span>
              <span className="era-admin-stat-label">Активные</span>
              <span className="era-admin-stat-note">{activeShare}% состава · 14 дней</span>
            </button>
            <button type="button" className="era-admin-stat" onClick={onOpenApplications}>
              <span className="era-admin-stat-value">{pending}</span>
              <span className="era-admin-stat-label">Новые заявки</span>
              <span className="era-admin-stat-note">Проверить регистрации →</span>
            </button>
            <button type="button" className="era-admin-stat" onClick={() => onOpenMetric("events_live", eventsLive)}>
              <span className="era-admin-stat-value">{eventsLive}</span>
              <span className="era-admin-stat-label">События</span>
              <span className="era-admin-stat-note">Текущие и ближайшие →</span>
            </button>
          </div>
        )}
      </section>

      <AdminAnalyticsHubScreen onAction={onAction} />

      <AdminGroup title="Инструменты">
        <ActionCell
          title="Редактировать Мини-апп"
          description="Экраны участника, тексты, кнопки, порядок и видимость блоков"
          leading="✎"
          onClick={onOpenMiniAppEditor}
        />
        <ActionCell
          title="Все инструменты"
          description="Поиск по всем функциям управления"
          leading="⌕"
          onClick={onOpenAllTools}
        />
      </AdminGroup>
    </div>
  );
}
