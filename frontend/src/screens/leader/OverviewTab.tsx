import { useEffect, useState } from "react";
import type { CSSProperties } from "react";
import {
  createLeaderAssignedTask,
  describeActionError,
  fetchLeaderOverview,
} from "../../api/client";
import { AvatarCluster } from "../../components/AvatarCluster";
import { Card } from "../../components/Card";
import { EmptyState } from "../../components/EmptyState";
import { MetricCard } from "../../components/MetricCard";
import { useAsync } from "../../hooks/useAsync";
import { getTelegramWebApp } from "../../telegram/webApp";
import type { LeaderParticipant } from "../../types/leader";

// Match TaskStatus / AdminWorkcenter labels — not open-task application states.
const TASK_STATUS_LABELS: Record<string, string> = {
  draft: "Черновик",
  new: "Новая",
  published: "Открыт набор",
  in_progress: "В работе",
  review: "На проверке",
  completed: "Выполнена",
  overdue: "Просрочена",
  cancelled: "Отменена",
};

const inputStyle = {
  width: "100%",
  maxWidth: "100%",
  minWidth: 0,
  boxSizing: "border-box",
  fontFamily: "var(--era-font-body)",
  minHeight: "2.75rem",
  padding: "0.625rem 0.75rem",
  borderRadius: "0.75rem",
  border: "1px solid var(--era-border)",
  background: "var(--era-surface)",
  color: "var(--era-text)",
} satisfies CSSProperties;

function openDirectMessage(participant: LeaderParticipant): { ok: boolean; reason?: string } {
  const webApp = getTelegramWebApp();
  if (participant.username) {
    const url = `https://t.me/${participant.username.replace(/^@/, "")}`;
    if (webApp?.openTelegramLink) {
      webApp.openTelegramLink(url);
      return { ok: true };
    }
    window.open(url, "_blank", "noopener,noreferrer");
    return { ok: true };
  }
  if (participant.telegram_id) {
    const url = `tg://user?id=${participant.telegram_id}`;
    if (webApp?.openLink) {
      webApp.openLink(url);
      return { ok: true };
    }
    window.location.href = url;
    return { ok: true };
  }
  return { ok: false, reason: "У участника нет @username и Telegram ID — напишите вручную в чате." };
}

function AssignTaskForm({
  participant,
  onDone,
  onCancel,
}: {
  participant: LeaderParticipant;
  onDone: () => void;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [deadline, setDeadline] = useState("");
  const [points, setPoints] = useState(40);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const name = `${participant.first_name}${participant.last_name ? ` ${participant.last_name}` : ""}`;

  const submit = async () => {
    if (!title.trim() || !description.trim() || !deadline) {
      setError("Заполните название, описание и срок.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await createLeaderAssignedTask({
        assignee_id: participant.id,
        title: title.trim(),
        description: description.trim(),
        deadline: new Date(deadline).toISOString(),
        points,
      });
      onDone();
    } catch (cause) {
      setError(describeActionError(cause));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card style={{ display: "grid", gap: "0.65rem" }}>
      <div>
        <strong>Задание участнику · {name}</strong>
        <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-secondary)", fontSize: "0.82rem", lineHeight: 1.45 }}>
          Личная задача одному человеку в зоне. Это не «поручение лидеру» и не открытый набор в чаты — человек получит сообщение в Telegram.
        </p>
      </div>
      <label style={{ display: "grid", gap: "0.3rem", fontSize: "0.8125rem", fontWeight: 600, color: "var(--era-text-muted)" }}>
        Название
        <input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Что нужно сделать" style={inputStyle} />
      </label>
      <label style={{ display: "grid", gap: "0.3rem", fontSize: "0.8125rem", fontWeight: 600, color: "var(--era-text-muted)" }}>
        Описание
        <textarea
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          placeholder="Контекст, критерий готово, куда сдать"
          rows={3}
          style={{ ...inputStyle, minHeight: "5rem", resize: "vertical" }}
        />
      </label>
      <label style={{ display: "grid", gap: "0.3rem", fontSize: "0.8125rem", fontWeight: 600, color: "var(--era-text-muted)" }}>
        Срок
        <input type="datetime-local" value={deadline} onChange={(event) => setDeadline(event.target.value)} style={inputStyle} />
      </label>
      <label style={{ display: "grid", gap: "0.3rem", fontSize: "0.8125rem", fontWeight: 600, color: "var(--era-text-muted)" }}>
        Баллы за результат
        <input
          type="number"
          min={10}
          max={200}
          step={10}
          value={points}
          onChange={(event) => setPoints(Number(event.target.value) || 40)}
          style={inputStyle}
        />
      </label>
      {error && <p style={{ margin: 0, color: "var(--era-error)", fontSize: "0.85rem" }}>{error}</p>}
      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
        <button type="button" className="era-btn-primary" disabled={busy} onClick={() => void submit()}>
          {busy ? "Отправляем…" : "Поставить задачу"}
        </button>
        <button type="button" disabled={busy} onClick={onCancel}>
          Отмена
        </button>
      </div>
    </Card>
  );
}

export function OverviewTab({
  initialAssigneeId = null,
  onAssigned,
}: {
  initialAssigneeId?: number | null;
  onAssigned?: () => void;
} = {}) {
  const [refreshKey, setRefreshKey] = useState(0);
  const state = useAsync(fetchLeaderOverview, [refreshKey]);
  const [assignTo, setAssignTo] = useState<LeaderParticipant | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [messageHint, setMessageHint] = useState<string | null>(null);

  useEffect(() => {
    if (state.status !== "ready" || initialAssigneeId == null) return;
    const person = state.data.participants.find((item) => item.id === initialAssigneeId) ?? null;
    if (person) setAssignTo(person);
  }, [state, initialAssigneeId]);

  if (state.status === "loading") {
    return <p style={{ color: "var(--era-text-muted)" }}>Загрузка…</p>;
  }
  if (state.status === "error") {
    return <EmptyState text="Не удалось загрузить данные." />;
  }

  const { data } = state;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <p style={{ margin: 0, color: "var(--era-text-secondary)", fontSize: "0.875rem", lineHeight: 1.45 }}>
        Здесь — контур вашей зоны. Счётчики ниже показывают объём, а не «срочно». Для срочного смотрите «Сегодня» на панели и статусы задач.
      </p>

      {(data.departments.length > 0 || data.directions.length > 0) && (
        <Card>
          {data.departments.length > 0 && <p style={{ margin: 0 }}>Отделы: {data.departments.join(", ")}</p>}
          {data.directions.length > 0 && (
            <p style={{ margin: data.departments.length > 0 ? "0.25rem 0 0" : 0 }}>
              Направления: {data.directions.join(", ")}
            </p>
          )}
        </Card>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(2, 1fr)", gap: "0.5rem" }}>
        <MetricCard label="Участники" value={data.participants.length} hint="Люди в вашем контуре" />
        <MetricCard label="Мероприятия" value={data.events.length} hint="События зоны (недавние)" />
        <MetricCard label="Проекты" value={data.projects.length} hint="Проекты в зоне" />
        <MetricCard label="Мои задачи" value={data.tasks.length} hint="Задачи, которые вы создали" />
      </div>

      {notice && <p style={{ margin: 0, color: "var(--era-success)", fontSize: "0.85rem" }}>{notice}</p>}
      {messageHint && <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "0.85rem" }}>{messageHint}</p>}

      {assignTo && (
        <AssignTaskForm
          participant={assignTo}
          onCancel={() => {
            setAssignTo(null);
            onAssigned?.();
          }}
          onDone={() => {
            setNotice(`Задача для ${assignTo.first_name} поставлена.`);
            setAssignTo(null);
            onAssigned?.();
            setRefreshKey((key) => key + 1);
          }}
        />
      )}

      <section>
        <h2 style={{ fontSize: "0.875rem", color: "var(--era-text-muted)", margin: "0 0 0.35rem" }}>
          Участники в контуре
        </h2>
        <p style={{ margin: "0 0 0.65rem", color: "var(--era-text-secondary)", fontSize: "0.8rem", lineHeight: 1.45 }}>
          «Дать задачу» — личное задание этому человеку. «Написать» — открыть Telegram. Открытый набор в чаты — в разделе «Задания участникам».
        </p>
        {data.participants.length === 0 ? (
          <EmptyState text="Участников в вашем контуре пока нет. Проверьте должность и зону: без отдела/направления список может быть пустым." />
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <Card style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.75rem" }}>
              <div>
                <strong>{data.participants.length} в команде</strong>
                <p style={{ margin: "0.2rem 0 0", color: "var(--era-text-muted)", fontSize: "0.8125rem" }}>
                  Люди, которые сейчас входят в вашу зону ответственности.
                </p>
              </div>
              <AvatarCluster
                people={data.participants.map((participant) => ({
                  id: participant.id,
                  firstName: participant.first_name,
                  lastName: participant.last_name,
                }))}
                max={6}
                size="sm"
              />
            </Card>
            {data.participants.map((participant) => {
              const name = `${participant.first_name} ${participant.last_name ?? ""}`.trim();
              return (
                <Card key={participant.id} style={{ display: "grid", gap: "0.55rem" }}>
                  <div>
                    <strong>{name}</strong>
                    <p style={{ margin: "0.2rem 0 0", color: "var(--era-text-muted)", fontSize: "0.8rem" }}>
                      {participant.username ? `@${participant.username}` : "без @username"}
                      {" · "}
                      статус: {participant.participation_status}
                    </p>
                  </div>
                  <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="era-btn-primary"
                      onClick={() => {
                        setNotice(null);
                        setMessageHint(null);
                        setAssignTo(participant);
                      }}
                    >
                      Дать задачу
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setNotice(null);
                        const result = openDirectMessage(participant);
                        setMessageHint(result.ok ? `Открываем переписку с ${name}.` : result.reason ?? null);
                      }}
                    >
                      Написать
                    </button>
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      </section>

      <section>
        <h2 style={{ fontSize: "0.875rem", color: "var(--era-text-muted)", margin: "0 0 0.35rem" }}>
          Мероприятия
        </h2>
        <p style={{ margin: "0 0 0.65rem", color: "var(--era-text-secondary)", fontSize: "0.8rem", lineHeight: 1.45 }}>
          События вашей зоны. Управление составом и афишей — в админке «События», если есть пакет «Мероприятия».
        </p>
        {data.events.length === 0 ? (
          <EmptyState text="Мероприятий в зоне пока нет." />
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
            {data.events.map((event) => (
              <Card key={event.id}>
                <strong>{event.title}</strong>
                <p style={{ margin: "0.25rem 0 0", color: "var(--era-text-muted)", fontSize: "0.85rem" }}>
                  {event.event_date} · {event.event_time}
                </p>
              </Card>
            ))}
          </div>
        )}
      </section>

      <section>
        <h2 style={{ fontSize: "0.875rem", color: "var(--era-text-muted)", margin: "0 0 0.35rem" }}>
          Проекты
        </h2>
        {data.projects.length === 0 ? (
          <EmptyState text="Проектов пока нет." />
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
            {data.projects.map((project) => (
              <Card key={project.id}>
                <strong style={{ display: "block", minWidth: 0, lineHeight: 1.3, overflowWrap: "anywhere", textWrap: "balance" }}>
                  {project.title.replace(/\s+/g, " ").trim() || "Без названия"}
                </strong>
              </Card>
            ))}
          </div>
        )}
      </section>

      <section>
        <h2 style={{ fontSize: "0.875rem", color: "var(--era-text-muted)", margin: "0 0 0.35rem" }}>
          Задачи, которые вы создали
        </h2>
        <p style={{ margin: "0 0 0.65rem", color: "var(--era-text-secondary)", fontSize: "0.8rem", lineHeight: 1.45 }}>
          Статусы: «На проверке» — ждут вашего решения; «В работе» — у исполнителя; «Просрочена» — срок вышел.
        </p>
        {data.tasks.length === 0 ? (
          <EmptyState text="Созданных задач пока нет. Поставьте первую с карточки человека выше." />
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
            {data.tasks.map((task) => (
              <Card key={task.id}>
                <strong>{task.title}</strong>
                <p style={{ margin: "0.25rem 0 0", color: "var(--era-text-muted)" }}>
                  {TASK_STATUS_LABELS[task.status] ?? "Статус обновлён"} · {task.points} баллов
                </p>
              </Card>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
