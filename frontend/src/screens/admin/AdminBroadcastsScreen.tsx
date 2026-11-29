import { useState } from "react";
import { fetchBroadcastHistory } from "../../api/adminEnriched";
import { Card } from "../../components/Card";
import { EmptyState } from "../../components/EmptyState";
import { useAsync } from "../../hooks/useAsync";
import { BroadcastPanel } from "./tools/BroadcastPanel";
import { RegistrantMessagePanel } from "./events/RegistrantMessagePanel";

export function AdminBroadcastsScreen({
  initialEventId = null,
  initialEventTitle = null,
  onClearEventTarget,
}: {
  initialEventId?: number | null;
  initialEventTitle?: string | null;
  onClearEventTarget?: () => void;
}) {
  const [section, setSection] = useState<"compose" | "history">("compose");
  const [refreshHistory, setRefreshHistory] = useState(0);
  const history = useAsync(() => fetchBroadcastHistory(), [refreshHistory]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem", minWidth: 0 }}>
      <div>
        <h1 style={{ margin: 0, fontSize: "var(--era-text-2xl)" }}>Рассылки</h1>
        <p style={{ margin: "0.3rem 0 0", color: "var(--era-text-muted)", fontSize: "0.85rem" }}>
          Написать рассылку (черновик сохраняется автоматически), проверить аудиторию и историю отправок.
        </p>
      </div>

      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
        <button
          type="button"
          className={section === "compose" ? "era-btn-primary" : undefined}
          onClick={() => setSection("compose")}
        >
          Написать рассылку
        </button>
        <button
          type="button"
          className={section === "history" ? "era-btn-primary" : undefined}
          onClick={() => {
            setSection("history");
            setRefreshHistory((k) => k + 1);
          }}
        >
          История и запланированные
        </button>
      </div>

      {section === "compose" && (
        <>
          {initialEventId && (
            <Card>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
                <strong>Аудитория: зарегистрированные на «{initialEventTitle || `Мероприятие #${initialEventId}`}»</strong>
                {onClearEventTarget && (
                  <button type="button" onClick={onClearEventTarget}>Сбросить</button>
                )}
              </div>
              <div style={{ marginTop: "0.65rem" }}>
                <RegistrantMessagePanel eventId={initialEventId} />
              </div>
            </Card>
          )}

          <BroadcastPanel persistDraft />
        </>
      )}

      {section === "history" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
          {history.status === "loading" && <EmptyState text="Загружаем историю рассылок…" />}
          {history.status === "error" && <EmptyState text="Не удалось загрузить историю рассылок." />}
          {history.status === "ready" && history.data.length === 0 && (
            <EmptyState text="Рассылок пока не было." />
          )}
          {history.status === "ready" &&
            history.data.map((item) => (
              <Card key={item.id}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
                  <strong>#{item.id} · {item.title}</strong>
                  <span style={{ fontSize: "0.78rem", color: "var(--era-text-muted)" }}>{item.status}</span>
                </div>
                <p style={{ margin: "0.35rem 0", whiteSpace: "pre-wrap", fontSize: "0.85rem" }}>
                  {item.text.slice(0, 220)}
                </p>
                <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--era-text-muted)" }}>
                  Аудитория: {item.audience_count} · Отправлено: {item.sent} · Ошибок: {item.errors}
                  {item.scheduled_at ? ` · Запланировано: ${new Date(item.scheduled_at).toLocaleString("ru-RU")}` : ""}
                </p>
              </Card>
            ))}
        </div>
      )}
    </div>
  );
}
