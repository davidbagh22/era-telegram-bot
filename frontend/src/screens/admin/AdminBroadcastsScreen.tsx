import { useEffect, useState } from "react";
import {
  fetchBroadcastDraft,
  fetchBroadcastHistory,
  saveBroadcastDraft,
} from "../../api/adminEnriched";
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
  const draftState = useAsync(() => fetchBroadcastDraft(), []);
  const [draftNote, setDraftNote] = useState("");
  const [scheduledAt, setScheduledAt] = useState("");
  const [draftSavedLabel, setDraftSavedLabel] = useState<string | null>(null);

  useEffect(() => {
    if (draftState.status === "ready" && draftState.data.draft) {
      setDraftNote(draftState.data.draft.text || "");
      setScheduledAt(draftState.data.draft.scheduled_at || "");
    }
  }, [draftState.status]);

  const handleSaveDraft = async () => {
    await saveBroadcastDraft({
      mode: "personal",
      audience: "all",
      filter_value: "",
      chat_key: "general",
      text: draftNote,
      event_id: initialEventId,
      scheduled_at: scheduledAt || null,
    });
    setDraftSavedLabel("Черновик сохранён");
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem", minWidth: 0 }}>
      <div>
        <h1 style={{ margin: 0, fontSize: "var(--era-text-2xl)" }}>Рассылки</h1>
        <p style={{ margin: "0.3rem 0 0", color: "var(--era-text-muted)", fontSize: "0.85rem" }}>
          Написать рассылку, сохранить черновик, проверить аудиторию и историю отправок.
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

          <Card>
            <details>
              <summary style={{ fontWeight: 700, cursor: "pointer" }}>
                Черновик и планирование{draftSavedLabel ? ` · ${draftSavedLabel}` : ""}
              </summary>
              <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem", marginTop: "0.6rem" }}>
                <textarea
                  rows={3}
                  value={draftNote}
                  onChange={(e) => {
                    setDraftNote(e.target.value);
                    setDraftSavedLabel(null);
                  }}
                  placeholder="Текст черновика сохраняется при выходе…"
                  style={{ width: "100%", boxSizing: "border-box" }}
                />
                <label>
                  Запланировать время (Ереван, опционально)
                  <input
                    type="datetime-local"
                    value={scheduledAt}
                    onChange={(e) => setScheduledAt(e.target.value)}
                    style={{ width: "100%", boxSizing: "border-box" }}
                  />
                </label>
                <button type="button" onClick={() => void handleSaveDraft()}>
                  Сохранить черновик
                </button>
              </div>
            </details>
          </Card>

          <BroadcastPanel />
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
