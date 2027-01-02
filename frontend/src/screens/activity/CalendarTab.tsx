import { plainTitle } from "../../utils/plainTitle";
import { fetchCalendar } from "../../api/client";
import { Card } from "../../components/Card";
import { EmptyState } from "../../components/EmptyState";
import { CalendarIcon } from "../../components/icons";
import { SkeletonList } from "../../components/Skeleton";
import { useAsync } from "../../hooks/useAsync";
import { formatFeedDateLine } from "../../utils/feedDate";

export function CalendarTab() {
  const state = useAsync(() => fetchCalendar(), []);

  if (state.status === "loading") {
    return <SkeletonList count={2} />;
  }
  if (state.status === "error") {
    return <EmptyState text="Не удалось загрузить календарь." actionLabel="Повторить" onAction={state.reload} />;
  }
  if (state.data.length === 0) {
    return (
      <EmptyState
        icon={<CalendarIcon />}
        title="Пока ничего не запланировано"
        text="Запишись на событие, и оно появится здесь вместе с твоими задачами."
        actionLabel="Открыть афишу"
        onAction={() => { window.location.hash = "#/events"; }}
      />
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      {state.data.map((item) => (
        <Card key={`${item.kind}-${item.id}`}>
          <div style={{ display: "flex", justifyContent: "space-between", gap: "0.75rem" }}>
            <strong style={{ minWidth: 0, overflowWrap: "break-word", hyphens: "auto" }}>{plainTitle(item.title)}</strong>
            <span style={{ color: "var(--era-text-muted)", fontSize: "0.75rem", flexShrink: 0, lineHeight: 2 }}>
              {item.kind === "event" ? "Мероприятие" : "Задача"}
            </span>
          </div>
          <p style={{ margin: "0.25rem 0 0", color: "var(--era-text-muted)" }}>
            {formatFeedDateLine({ date: item.date, time: item.time })}
          </p>
        </Card>
      ))}
    </div>
  );
}
