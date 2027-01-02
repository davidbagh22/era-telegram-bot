import { plainTitle } from "../../utils/plainTitle";
import { fetchHistory } from "../../api/client";
import { Card } from "../../components/Card";
import { EmptyState } from "../../components/EmptyState";
import { HistoryIcon } from "../../components/icons";
import { SkeletonList } from "../../components/Skeleton";
import { useAsync } from "../../hooks/useAsync";
import { formatFeedDateLine } from "../../utils/feedDate";

const KIND_LABELS: Record<string, string> = {
  event_attended: "Мероприятие",
  task_completed: "Задача",
  portfolio: "Портфолио",
  points: "Баллы",
};

export function HistoryTab() {
  const state = useAsync(() => fetchHistory(), []);

  if (state.status === "loading") {
    return <SkeletonList count={2} />;
  }
  if (state.status === "error") {
    return <EmptyState text="Не удалось загрузить историю." actionLabel="Повторить" onAction={state.reload} />;
  }
  if (state.data.length === 0) {
    return (
      <EmptyState
        icon={<HistoryIcon />}
        title="История начнётся с первого участия"
        text="Здесь соберутся посещённые события, выполненные задачи и баллы."
        actionLabel="Открыть афишу"
        onAction={() => { window.location.hash = "#/events"; }}
      />
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      {state.data.map((entry, index) => (
        <Card key={index}>
          <div style={{ display: "flex", justifyContent: "space-between", gap: "0.75rem" }}>
            <strong style={{ minWidth: 0, overflowWrap: "break-word", hyphens: "auto" }}>{plainTitle(entry.title)}</strong>
            <span style={{ color: "var(--era-text-muted)", fontSize: "0.75rem", flexShrink: 0, lineHeight: 2 }}>
              {KIND_LABELS[entry.kind] ?? entry.kind}
            </span>
          </div>
          <p style={{ margin: "0.25rem 0 0", color: "var(--era-text-muted)" }}>
            {[formatFeedDateLine({ date: entry.date, fallback: entry.date }), entry.detail].filter(Boolean).join(" · ")}
          </p>
        </Card>
      ))}
    </div>
  );
}
