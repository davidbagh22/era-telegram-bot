import { fetchRecentRegistrations } from "../../api/client";
import { Card } from "../../components/Card";
import { useAsync } from "../../hooks/useAsync";
import { formatYerevanDateTime } from "./adminFormat";

export function AdminRecentRegistrations({ onOpen }: { onOpen: () => void }) {
  const recent = useAsync(() => fetchRecentRegistrations(5), []);
  return (
    <section className="era-admin-group" aria-label="Последние записи">
      <h2>Последние записи</h2>
      {recent.status === "loading" && <p className="era-admin-attention-clear">Загружаем записи…</p>}
      {recent.status === "error" && (
        <p role="status" className="era-admin-attention-clear">Не удалось загрузить последние записи. Списки есть в «Мероприятия и участники».</p>
      )}
      {recent.status === "ready" && recent.data.length === 0 && (
        <p className="era-admin-attention-clear">Пока никто не записался на мероприятия.</p>
      )}
      {recent.status === "ready" && recent.data.length > 0 && (
        <Card style={{ padding: "0.25rem 1rem" }}>
          <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
            {recent.data.map((item, index) => (
              <li key={item.registration_id} style={{ borderTop: index === 0 ? "none" : "1px solid var(--era-border)" }}>
                <button
                  type="button"
                  onClick={onOpen}
                  style={{ appearance: "none", border: 0, background: "transparent", width: "100%", minHeight: 56, textAlign: "left", padding: "0.75rem 0", display: "flex", justifyContent: "space-between", gap: "0.75rem", color: "inherit", cursor: "pointer" }}
                >
                  <span style={{ minWidth: 0 }}>
                    <strong style={{ display: "block", overflowWrap: "anywhere" }}>{item.participant_name}</strong>
                    <span style={{ display: "block", color: "var(--era-text-muted)", fontSize: "0.8rem", overflowWrap: "anywhere" }}>
                      {item.event_title}{item.status === "waitlist" ? " · лист ожидания" : ""}
                    </span>
                  </span>
                  <span style={{ flexShrink: 0, color: "var(--era-text-muted)", fontSize: "0.78rem" }}>{formatYerevanDateTime(item.registered_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </section>
  );
}
