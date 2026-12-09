import { useRef, useState } from "react";
import {
  describeActionError,
  fetchWorkRoster,
  fetchWorkScopes,
  fetchWorkTasks,
  workWrite,
  type WorkScope,
  type WorkTask,
} from "../../api/client";
import { Card } from "../../components/Card";
import { EmptyState } from "../../components/EmptyState";
import { useAsync } from "../../hooks/useAsync";

const STATUS_LABELS: Record<string, string> = {
  new: "Открыта",
  published: "Открыта",
  in_progress: "В работе",
  review: "Ждёт проверки",
  completed: "Принято",
  cancelled: "Отменена",
  overdue: "Просрочено",
};

const MEMBER_STATUS: Record<string, string> = {
  joined: "в команде",
  invited: "ждёт ответа",
  declined: "не сможет",
  left: "вышел",
};

function yerevanPresetIso(daysOffset: number): string {
  const now = new Date();
  const ymd = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Yerevan",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(now.getTime() + daysOffset * 86_400_000));
  return `${ymd}T23:59:00+04:00`;
}

function formatYerevan(iso: string | null | undefined): string {
  if (!iso) return "Без срока";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${new Intl.DateTimeFormat("ru-RU", {
    timeZone: "Asia/Yerevan",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(d)} (Ереван)`;
}

function scopePayload(scopes: WorkScope[], key: string) {
  const scope = scopes.find((s) => `${s.kind}:${s.id}` === key) ?? scopes[0];
  return {
    department_id: scope?.kind === "department" ? scope.id : null,
    direction_id: scope?.kind === "direction" ? scope.id : null,
  };
}

export function AdminLeadersTasksPanel({ initialOpenCreate = false }: { initialOpenCreate?: boolean }) {
  const [refresh, setRefresh] = useState(0);
  const [filter, setFilter] = useState<"active" | "review" | "overdue" | "no_resp" | "completed" | "all">("active");
  const [showCreate, setShowCreate] = useState(initialOpenCreate);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [deadlineMode, setDeadlineMode] = useState<"today" | "tomorrow" | "custom">("tomorrow");
  const [customDeadline, setCustomDeadline] = useState("");
  const [selectedInvitees, setSelectedInvitees] = useState<number[]>([]);
  const [proposedResp, setProposedResp] = useState<string>("");
  const [priority, setPriority] = useState<"normal" | "urgent">("normal");
  const [scopeKey, setScopeKey] = useState("");
  const [previewOpen, setPreviewOpen] = useState(false);

  const [selected, setSelected] = useState<WorkTask | null>(null);
  const [comment, setComment] = useState("");
  const [materialText, setMaterialText] = useState("");
  const [materialLink, setMaterialLink] = useState("");
  const [respTarget, setRespTarget] = useState("");
  const [newDeadline, setNewDeadline] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const requestKeyRef = useRef<{ sig: string; key: string } | null>(null);

  const tasksState = useAsync(fetchWorkTasks, [refresh]);
  const rosterState = useAsync(fetchWorkRoster, [refresh]);
  const scopesState = useAsync(fetchWorkScopes, [refresh]);

  const roster = rosterState.status === "ready" ? rosterState.data : [];
  const taskScopes = scopesState.status === "ready" ? scopesState.data.tasks : [];
  const allTasks = tasksState.status === "ready" ? tasksState.data : [];

  const computedDeadlineIso = (): string | null => {
    if (deadlineMode === "today") return yerevanPresetIso(0);
    if (deadlineMode === "tomorrow") return yerevanPresetIso(1);
    if (!customDeadline) return null;
    return `${customDeadline}:00+04:00`;
  };

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await fn();
      setRefresh((k) => k + 1);
    } catch (e) {
      setError(describeActionError(e));
    } finally {
      setBusy(false);
    }
  };

  const runAction = async (actionName: string, extra: Record<string, unknown> = {}) => {
    if (!selected) return;
    await run(async () => {
      const updated = (await workWrite(`tasks/${selected.id}/action`, { action: actionName, ...extra })) as WorkTask;
      setSelected(updated);
      setNotice("Сохранено.");
    });
  };

  const toggleInvitee = (uid: number) => {
    setSelectedInvitees((prev) => (prev.includes(uid) ? prev.filter((id) => id !== uid) : [...prev, uid]));
    setPreviewOpen(false);
  };

  const createLeadersTask = async () => {
    const deadlineIso = computedDeadlineIso();
    const payload = {
      title: title.trim(),
      description: description.trim(),
      deadline: deadlineIso,
      priority,
      invitee_ids: selectedInvitees,
      proposed_responsible_id: proposedResp ? Number(proposedResp) : null,
      ...scopePayload(taskScopes, scopeKey),
    };
    const sig = JSON.stringify(payload);
    if (requestKeyRef.current?.sig !== sig) {
      requestKeyRef.current = { sig, key: crypto.randomUUID() };
    }
    await run(async () => {
      const created = (await workWrite("tasks", { ...payload, request_key: requestKeyRef.current!.key })) as WorkTask;
      setTitle("");
      setDescription("");
      setSelectedInvitees([]);
      setProposedResp("");
      setShowCreate(false);
      setPreviewOpen(false);
      requestKeyRef.current = null;
      if (created.delivery_status === "sent" || created.telegram_url) {
        setNotice("Задание лидерам опубликовано в теме «Задачи» чата лидеров.");
      } else if (created.delivery_status === "review_required") {
        setError("Задание создано, но Telegram не подтвердил отправку. Проверьте чат лидеров вручную, чтобы не создать дубль.");
      } else {
        setError(
          `Задание создано, но не ушло в чат лидеров${created.delivery_error ? `: ${created.delivery_error}` : "."}`,
        );
      }
    });
  };

  const retryTaskDelivery = async (taskId: number) => {
    await run(async () => {
      const updated = (await workWrite(`tasks/${taskId}/action`, { action: "retry_delivery" })) as WorkTask;
      if (selected?.id === updated.id) setSelected(updated);
      if (updated.delivery_status === "sent" || updated.telegram_url) {
        setNotice("Задание отправлено в тему «Задачи» чата лидеров.");
      } else if (updated.delivery_status === "review_required") {
        setError("Статус отправки неопределён. Проверьте чат лидеров вручную, чтобы не создать дубль.");
      } else {
        setError(
          `Отправить в чат лидеров не удалось${updated.delivery_error ? `: ${updated.delivery_error}` : "."}`,
        );
      }
    });
  };

  const filtered = allTasks.filter((t) => {
    const isOverdue = Boolean(t.deadline && Date.parse(t.deadline) < Date.now() && !["completed", "cancelled"].includes(t.status));
    if (filter === "all") return true;
    if (filter === "active") return !["completed", "cancelled"].includes(t.status);
    if (filter === "review") return t.status === "review";
    if (filter === "overdue") return isOverdue || t.status === "overdue";
    if (filter === "no_resp") return t.assignee_id === null && !["completed", "cancelled"].includes(t.status);
    if (filter === "completed") return t.status === "completed";
    return true;
  });

  const inputStyle = { width: "100%", maxWidth: "100%", boxSizing: "border-box" as const, minWidth: 0 };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem", minWidth: 0 }}>
      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center" }}>
        <button
          type="button"
          className="era-btn-primary"
          onClick={() => {
            setShowCreate((v) => !v);
            setPreviewOpen(false);
          }}
        >
          {showCreate ? "Скрыть форму" : "＋ Поручение лидеру"}
        </button>
        <button type="button" onClick={() => setRefresh((k) => k + 1)} disabled={busy}>
          Обновить
        </button>
      </div>

      {error && <p role="alert" style={{ color: "var(--era-error)", margin: 0 }}>{error}</p>}
      {notice && <p role="status" style={{ color: "var(--era-text-muted)", margin: 0 }}>{notice}</p>}

      {showCreate && (
        <Card style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
          <h3 style={{ margin: 0 }}>Новое поручение лидеру</h3>
          <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-secondary)", fontSize: "0.82rem", lineHeight: 1.45 }}>
            Что это значит: задача для лидеров/руководителей зоны в чат лидеров. Не путать с «Заданием участнику» (открытый набор в чаты ЭРА).
          </p>
          <label>
            Текст поручения *
            <input style={inputStyle} maxLength={255} value={title} onChange={(e) => { setTitle(e.target.value); setPreviewOpen(false); }} placeholder="Что нужно сделать?" />
          </label>
          <label>
            Описание (опционально)
            <textarea style={inputStyle} rows={2} maxLength={5000} value={description} onChange={(e) => { setDescription(e.target.value); setPreviewOpen(false); }} placeholder="Детали, ссылки, критерии результата" />
          </label>

          <div>
            <span style={{ display: "block", fontSize: "0.82rem", color: "var(--era-text-muted)", marginBottom: "0.3rem" }}>Срок (время по Еревану) *</span>
            <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
              {([["today", "Сегодня"], ["tomorrow", "Завтра"], ["custom", "Выбрать дату и время"]] as const).map(([m, label]) => (
                <button
                  key={m}
                  type="button"
                  className={deadlineMode === m ? "era-btn-primary" : undefined}
                  onClick={() => { setDeadlineMode(m); setPreviewOpen(false); }}
                >
                  {label}
                </button>
              ))}
            </div>
            {deadlineMode === "custom" && (
              <label style={{ display: "flex", flexDirection: "column", gap: "0.25rem", marginTop: "0.45rem", fontSize: "0.82rem", color: "var(--era-text-muted)" }}>
                Дата и время (Ереван)
                <input
                  type="datetime-local"
                  style={inputStyle}
                  value={customDeadline}
                  onChange={(e) => { setCustomDeadline(e.target.value); setPreviewOpen(false); }}
                />
              </label>
            )}
          </div>

          <details>
            <summary style={{ cursor: "pointer" }}>Выбрать конкретных лидеров, ответственного и приоритет</summary>
            <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem", marginTop: "0.5rem" }}>
              <label>
                Команда / направление
                <select style={inputStyle} value={scopeKey || `${taskScopes[0]?.kind ?? ""}:${taskScopes[0]?.id ?? ""}`} onChange={(e) => setScopeKey(e.target.value)}>
                  {taskScopes.map((s) => (
                    <option key={`${s.kind}:${s.id}`} value={`${s.kind}:${s.id}`}>{s.name}</option>
                  ))}
                </select>
              </label>
              <div>
                <span style={{ display: "block", fontSize: "0.82rem", marginBottom: "0.25rem" }}>Пригласить конкретных лидеров (иначе открыто всем с доступом):</span>
                <div style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                  {roster.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      className={selectedInvitees.includes(p.id) ? "era-btn-primary" : undefined}
                      onClick={() => toggleInvitee(p.id)}
                      style={{ fontSize: "0.78rem", padding: "0.25rem 0.55rem", minHeight: "auto" }}
                    >
                      {p.name}
                    </button>
                  ))}
                </div>
              </div>
              <label>
                Предложить роль ответственного (опционально)
                <select style={inputStyle} value={proposedResp} onChange={(e) => setProposedResp(e.target.value)}>
                  <option value="">Назначу после отклика команды</option>
                  {roster.map((p) => (
                    <option key={p.id} value={p.id}>{p.name}</option>
                  ))}
                </select>
              </label>
              <label style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                <input type="checkbox" checked={priority === "urgent"} onChange={(e) => setPriority(e.target.checked ? "urgent" : "normal")} />
                Срочный приоритет
              </label>
            </div>
          </details>

          {!previewOpen ? (
            <button
              type="button"
              className="era-btn-primary"
              disabled={!title.trim() || !computedDeadlineIso() || busy}
              onClick={() => setPreviewOpen(true)}
            >
              Предпросмотр перед публикацией
            </button>
          ) : (
            <Card style={{ borderStyle: "dashed", display: "flex", flexDirection: "column", gap: "0.35rem" }}>
              <strong>Предпросмотр публикации в тему «Задачи» чата лидеров</strong>
              <p style={{ margin: 0 }}><strong>{title}</strong></p>
              {description && <p style={{ margin: 0, whiteSpace: "pre-wrap", fontSize: "0.85rem" }}>{description}</p>}
              <p style={{ margin: 0, fontSize: "0.85rem" }}>Срок: <strong>{formatYerevan(computedDeadlineIso())}</strong></p>
              <p style={{ margin: 0, fontSize: "0.85rem" }}>
                Аудитория: {selectedInvitees.length > 0 ? `выбрано лидеров (${selectedInvitees.length})` : "все лидеры с доступом"}
              </p>
              {proposedResp && (
                <p style={{ margin: 0, fontSize: "0.85rem" }}>
                  Предложен ответственным: {roster.find((p) => String(p.id) === proposedResp)?.name ?? `#${proposedResp}`}
                </p>
              )}
              <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.4rem" }}>
                <button type="button" className="era-btn-primary" disabled={busy} onClick={() => void createLeadersTask()}>
                  {busy ? "Публикуем…" : "Опубликовать задачу"}
                </button>
                <button type="button" onClick={() => setPreviewOpen(false)}>Изменить</button>
              </div>
            </Card>
          )}
        </Card>
      )}

      <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }} role="group" aria-label="Фильтр задач лидерам">
        {([
          ["active", "В работе"],
          ["no_resp", "Нет ответственного"],
          ["review", "На проверке"],
          ["overdue", "Просрочено"],
          ["completed", "Принято"],
          ["all", "Все"],
        ] as const).map(([value, label]) => (
          <button
            key={value}
            type="button"
            className={filter === value ? "era-btn-primary" : undefined}
            aria-pressed={filter === value}
            onClick={() => setFilter(value)}
          >
            {label}
          </button>
        ))}
      </div>

      {tasksState.status === "loading" && <EmptyState text="Загружаем задания лидерам…" />}
      {tasksState.status === "error" && <EmptyState text="Не удалось загрузить задания лидерам." />}
      {tasksState.status === "ready" && filtered.length === 0 && (
        <EmptyState text="В этом фильтре пока нет заданий." />
      )}

      {filtered.map((t) => {
        const overdue = Boolean(t.deadline && Date.parse(t.deadline) < Date.now() && !["completed", "cancelled"].includes(t.status));
        return (
          <Card key={t.id} style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", alignItems: "baseline" }}>
              <strong>#{t.id} · {t.title}</strong>
              <span style={{ fontSize: "0.78rem", color: overdue ? "var(--era-error)" : "var(--era-text-muted)", flexShrink: 0 }}>
                {overdue ? "Просрочено" : STATUS_LABELS[t.status] ?? t.status}
              </span>
            </div>
            <p style={{ margin: 0, fontSize: "0.84rem", color: "var(--era-text-muted)" }}>
              Ответственный: <strong>{t.assignee_name}</strong>
              {t.responsible_confirmed === false ? " (ждёт подтверждения)" : ""} · Команда: <strong>{t.team_count ?? 0}</strong>
            </p>
            <p style={{ margin: 0, fontSize: "0.82rem", color: "var(--era-text-muted)" }}>
              Срок: {formatYerevan(t.deadline)}
            </p>
            {t.blocker && <p style={{ margin: 0, fontSize: "0.82rem", color: "var(--era-error)" }}>Нужна помощь: {t.blocker}</p>}
            {t.delivery_status !== "sent" && !t.telegram_url && (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.3rem", padding: "0.5rem 0.65rem", borderRadius: "0.75rem", border: "1px solid var(--era-border)", background: "var(--era-bg-soft)" }}>
                <span style={{ fontSize: "0.8rem", color: "var(--era-error)", overflowWrap: "anywhere" }}>
                  {t.delivery_status === "review_required"
                    ? "Отправка в чат лидеров требует проверки вручную (чтобы не создать дубль)."
                    : `Не доставлено в чат лидеров${t.delivery_error ? `: ${t.delivery_error}` : "."}`}
                </span>
                {t.delivery_status !== "review_required" && Boolean(t.delivery_error?.includes("/leaders_repair")) && (
                  <span style={{ fontSize: "0.78rem", color: "var(--era-text-muted)", overflowWrap: "anywhere" }}>
                    Сначала подтвердите панель в Telegram командой из сообщения выше, иначе повтор снова упрётся в ту же блокировку.
                  </span>
                )}
                {t.delivery_status !== "review_required" && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void retryTaskDelivery(t.id)}
                    style={{ alignSelf: "flex-start" }}
                  >
                    {t.delivery_error?.includes("/leaders_repair")
                      ? "После сверки: повторить отправку"
                      : "Повторить отправку в чат"}
                  </button>
                )}
              </div>
            )}
            <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap", marginTop: "0.25rem" }}>
              <button
                type="button"
                onClick={() => {
                  setSelected(t);
                  setRespTarget(t.assignee_id ? String(t.assignee_id) : "");
                  setComment("");
                  setMaterialText("");
                  setMaterialLink("");
                  setNewDeadline("");
                }}
              >
                Открыть карточку
              </button>
              {t.telegram_url && (
                <a href={t.telegram_url} target="_blank" rel="noreferrer" style={{ alignSelf: "center", fontSize: "0.82rem" }}>
                  В чате лидеров ↗
                </a>
              )}
            </div>
          </Card>
        );
      })}

      {selected && (
        <Card style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
            <h3 style={{ margin: 0 }}>#{selected.id} · {selected.title}</h3>
            <button type="button" onClick={() => setSelected(null)}>Закрыть</button>
          </div>
          {selected.description && <p style={{ margin: 0, whiteSpace: "pre-wrap", fontSize: "0.88rem" }}>{selected.description}</p>}
          <p style={{ margin: 0, fontSize: "0.84rem" }}>
            Статус: <strong>{STATUS_LABELS[selected.status] ?? selected.status}</strong> · Срок: <strong>{formatYerevan(selected.deadline)}</strong>
          </p>
          <p style={{ margin: 0, fontSize: "0.84rem" }}>
            Ответственный: <strong>{selected.assignee_name}</strong>
            {selected.responsible_confirmed === false ? " (ждёт подтверждения)" : ""}
          </p>

          {selected.next_reminder && (
            <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--era-text-muted)" }}>
              Ближайшее напоминание: {formatYerevan(selected.next_reminder.scheduled_at)} ({selected.next_reminder.recipient_name || selected.next_reminder.recipient_role}, {selected.next_reminder.channel})
            </p>
          )}

          <div>
            <strong>Команда ({selected.team?.length ?? 0})</strong>
            {(selected.team ?? []).length === 0 ? (
              <p style={{ margin: "0.25rem 0 0", fontSize: "0.82rem", color: "var(--era-text-muted)" }}>Пока никто не нажал «Беру».</p>
            ) : (
              (selected.team ?? []).map((m) => (
                <p key={m.user_id} style={{ margin: "0.2rem 0", fontSize: "0.84rem" }}>
                  • <strong>{m.name}</strong> — {MEMBER_STATUS[m.status] ?? m.status}
                  {m.is_responsible ? " · ответственный" : ""}
                  {m.joined_at ? ` (${formatYerevan(m.joined_at)})` : ""}
                </p>
              ))
            )}
          </div>

          {!["completed", "cancelled"].includes(selected.status) && (
            <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
              <button type="button" disabled={busy} onClick={() => void runAction("join")}>✋ Беру</button>
              <button type="button" disabled={busy} onClick={() => void runAction("invite_accept")}>Принимаю</button>
              <button type="button" disabled={busy} onClick={() => void runAction("invite_decline")}>Не смогу</button>
              <button type="button" disabled={busy} onClick={() => void runAction("leave")}>Выйти</button>
            </div>
          )}

          {!["completed", "cancelled"].includes(selected.status) && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem", paddingTop: "0.4rem", borderTop: "1px solid var(--era-border)" }}>
              <label>
                Назначить ответственного за общий итог
                <select style={inputStyle} value={respTarget} onChange={(e) => setRespTarget(e.target.value)}>
                  <option value="">Не назначен</option>
                  {roster.map((p) => (
                    <option key={p.id} value={p.id}>{p.name}</option>
                  ))}
                </select>
              </label>
              <button type="button" className="era-btn-primary" disabled={busy} onClick={() => void runAction("assign", { assignee_id: respTarget ? Number(respTarget) : null })}>
                Сохранить ответственного
              </button>
            </div>
          )}

          <div>
            <strong>Материалы команды ({selected.materials?.length ?? 0})</strong>
            {(selected.materials ?? []).map((mat) => (
              <p key={mat.id} style={{ margin: "0.2rem 0", fontSize: "0.84rem" }}>
                • {mat.user_name}: {mat.text} {mat.link ? <a href={mat.link} target="_blank" rel="noreferrer">{mat.link}</a> : null}
              </p>
            ))}
            {!["completed", "cancelled"].includes(selected.status) && (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.35rem", marginTop: "0.35rem" }}>
                <input style={inputStyle} value={materialText} onChange={(e) => setMaterialText(e.target.value)} placeholder="Добавить текст материала…" />
                <input style={inputStyle} value={materialLink} onChange={(e) => setMaterialLink(e.target.value)} placeholder="Ссылка https://… (опционально)" />
                <button
                  type="button"
                  disabled={busy || (!materialText.trim() && !materialLink.trim())}
                  onClick={() => void runAction("add_material", { comment: materialText, link: materialLink }).then(() => { setMaterialText(""); setMaterialLink(""); })}
                >
                  Добавить материал
                </button>
              </div>
            )}
          </div>

          {selected.submissions.length > 0 && (
            <div>
              <strong>Сданные результаты ({selected.submissions.length})</strong>
              {selected.submissions.map((s) => (
                <p key={s.id} style={{ margin: "0.2rem 0", fontSize: "0.84rem" }}>
                  • [{s.status}] {s.text || "Вложение"}{s.comment ? ` · Комментарий: ${s.comment}` : ""}
                </p>
              ))}
            </div>
          )}

          {!["completed", "cancelled"].includes(selected.status) && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.45rem", paddingTop: "0.4rem", borderTop: "1px solid var(--era-border)" }}>
              <textarea style={inputStyle} rows={2} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Комментарий к сдаче, возврату или запросу помощи…" />
              <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
                {selected.status === "review" ? (
                  <>
                    <button type="button" className="era-btn-primary" disabled={busy} onClick={() => void runAction("accept")}>Принять</button>
                    <button type="button" disabled={busy || !comment.trim()} onClick={() => void runAction("return", { comment })}>Вернуть с комментарием</button>
                  </>
                ) : (
                  <>
                    <button type="button" className="era-btn-primary" disabled={busy} onClick={() => void runAction("submit", { comment })}>Сдать результат</button>
                    <button type="button" disabled={busy || !comment.trim()} onClick={() => void runAction("block", { comment })}>Нужна помощь</button>
                  </>
                )}
              </div>
              <details>
                <summary style={{ cursor: "pointer" }}>Срок, рабочая тема и отмена</summary>
                <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem", marginTop: "0.4rem" }}>
                  <label style={{ display: "flex", flexDirection: "column", gap: "0.25rem", fontSize: "0.82rem", color: "var(--era-text-muted)" }}>
                    Новый срок (Ереван)
                    <input type="datetime-local" style={inputStyle} value={newDeadline} onChange={(e) => setNewDeadline(e.target.value)} />
                  </label>
                  <button type="button" disabled={busy} onClick={() => void runAction("deadline", { deadline: newDeadline ? `${newDeadline}:00+04:00` : null })}>
                    {newDeadline ? "Перенести срок" : "Убрать срок"}
                  </button>
                  {selected.working_topic_url ? (
                    <a href={selected.working_topic_url} target="_blank" rel="noreferrer">
                      Рабочая тема в чате лидеров {selected.working_topic_closed ? "(закрыта)" : ""} ↗
                    </a>
                  ) : (
                    <button type="button" disabled={busy} onClick={() => void runAction("open_topic")}>
                      Открыть рабочую тему в чате лидеров
                    </button>
                  )}
                  <button type="button" disabled={busy} onClick={() => { if (window.confirm("Отменить задачу?")) void runAction("cancel"); }}>
                    Отменить задачу
                  </button>
                </div>
              </details>
            </div>
          )}

          <details>
            <summary style={{ cursor: "pointer" }}>История ({selected.history.length})</summary>
            {selected.history.map((h, i) => (
              <p key={i} style={{ margin: "0.15rem 0", fontSize: "0.8rem", color: "var(--era-text-muted)" }}>
                {formatYerevan(h.at)} · {h.action}
              </p>
            ))}
          </details>
        </Card>
      )}
    </div>
  );
}
