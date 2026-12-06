import { useState } from "react";
import { fetchBroadcastHistory } from "../../api/adminEnriched";
import { ActionCell } from "../../components/ActionCell";
import { AdminBackButton, AdminGroup, AdminSectionHeader } from "../../components/AdminSection";
import { Card } from "../../components/Card";
import { EmptyState } from "../../components/EmptyState";
import { useAsync } from "../../hooks/useAsync";
import { formatYerevanDateTime, statusLabel } from "./adminFormat";
import { RegistrantMessagePanel } from "./events/RegistrantMessagePanel";
import { BroadcastPanel } from "./tools/BroadcastPanel";

export type BroadcastsTool = "comms-chats" | "comms-greetings" | "comms-channel" | "comms-autocontent" | "surveys";

const CHANNEL_TOOLS: { key: BroadcastsTool; title: string; description: string; leading: string }[] = [
  { key: "comms-chats", title: "Чаты", description: "Привязка, доступ, вопросы и ответы, состояние системы", leading: "#" },
  { key: "comms-greetings", title: "Приветствия", description: "Как ЭРА встречает новых участников в рабочих чатах", leading: "✦" },
  { key: "comms-channel", title: "Канал ЭРА", description: "Согласование точного текста дневной публикации", leading: "▣" },
  { key: "comms-autocontent", title: "Автоконтент", description: "09:00, 18:00, вызовы недели, темы месяца и праздники", leading: "◉" },
];

export function AdminBroadcastsScreen({
  initialEventId = null,
  initialEventTitle = null,
  initialView = null,
  onClearEventTarget,
  onOpenTool,
}: {
  initialEventId?: number | null;
  initialEventTitle?: string | null;
  initialView?: "compose" | "history" | null;
  onClearEventTarget?: () => void;
  onOpenTool?: (tool: BroadcastsTool) => void;
}) {
  // Form-first: the tab opens the compose form, not a menu.
  const [view, setView] = useState<"compose" | "history" | "more">(
    initialView === "history" ? "history" : "compose",
  );
  const [refreshHistory, setRefreshHistory] = useState(0);
  const history = useAsync(() => fetchBroadcastHistory(), [refreshHistory]);

  const openHistory = () => {
    setView("history");
    setRefreshHistory((k) => k + 1);
  };

  if (view === "history") {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "1rem", minWidth: 0 }}>
        <AdminBackButton label="К рассылке" onClick={() => setView("compose")} />
        <AdminSectionHeader title="История и запланированные" description="Последние 30 рассылок: аудитория, доставка и ошибки." />
        <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
          {history.status === "loading" && <EmptyState text="Загружаем историю рассылок…" />}
          {history.status === "error" && <EmptyState text="Не удалось загрузить историю рассылок." />}
          {history.status === "ready" && history.data.length === 0 && <EmptyState text="Рассылок пока не было." />}
          {history.status === "ready" &&
            history.data.map((item) => (
              <Card key={item.id}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "0.5rem" }}>
                  <strong style={{ minWidth: 0, overflowWrap: "anywhere" }}>{item.title}</strong>
                  <span style={{ flexShrink: 0, fontSize: "0.78rem", color: "var(--era-text-muted)" }}>{statusLabel(item.status)}</span>
                </div>
                <p style={{ margin: "0.5rem 0", whiteSpace: "pre-wrap", fontSize: "0.85rem" }}>{item.text.slice(0, 220)}</p>
                <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--era-text-muted)" }}>
                  Аудитория: {item.audience_count} · Отправлено: {item.sent} · Ошибок: {item.errors}
                  {item.scheduled_at ? ` · Запланировано на ${formatYerevanDateTime(item.scheduled_at)}` : ""}
                </p>
              </Card>
            ))}
        </div>
      </div>
    );
  }

  if (view === "more") {
    return (
      <div className="era-admin-hub">
        <AdminBackButton label="К рассылке" onClick={() => setView("compose")} />
        <AdminSectionHeader title="Ещё по рассылкам" description="Чаты, канал и опросы." />
        {onOpenTool && (
          <>
            <AdminGroup title="Чаты и канал">
              {CHANNEL_TOOLS.map((tool) => (
                <ActionCell key={tool.key} title={tool.title} description={tool.description} leading={tool.leading} onClick={() => onOpenTool(tool.key)} />
              ))}
            </AdminGroup>
            <AdminGroup title="Обратная связь">
              <ActionCell title="Опросы" description="Создать опрос, отправить участникам и посмотреть ответы" leading="?" onClick={() => onOpenTool("surveys")} />
            </AdminGroup>
          </>
        )}
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1rem", minWidth: 0 }}>
      <AdminSectionHeader title="Написать рассылку" description="Одна форма: текст, кому или куда, затем проверка перед отправкой.">
        <button type="button" onClick={openHistory}>История</button>
        {onOpenTool && <button type="button" onClick={() => setView("more")}>Ещё</button>}
      </AdminSectionHeader>
      {initialEventId && (
        <Card>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
            <strong>Аудитория: зарегистрированные на «{initialEventTitle || `Мероприятие #${initialEventId}`}»</strong>
            {onClearEventTarget && (
              <button type="button" onClick={onClearEventTarget}>Сбросить</button>
            )}
          </div>
          <div style={{ marginTop: "0.75rem" }}>
            <RegistrantMessagePanel eventId={initialEventId} />
          </div>
        </Card>
      )}
      <BroadcastPanel persistDraft />
    </div>
  );
}
