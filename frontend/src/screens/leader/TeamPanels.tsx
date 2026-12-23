import { useState } from "react";
import { goalsApi } from "../../api/client";
import { localDate, localTime } from "../../hooks/useGoals2027";
import type { Board, LeaderRow, TeamMember } from "../../types/goals2027";

const share = (part: number, whole: number) => whole ? `${part} из ${whole}` : "—";

/** One line of measured figures: deadlines, weekly reports, position minimums, overdue work. */
function Figures({ row }: { row: LeaderRow }) {
  return <small>
    Сроки {share(row.on_time, row.due)} · Отчёты {share(row.reports, row.weeks)} · Минимумы {share(row.goal_done, row.goal_total)}
    {row.overdue > 0 && <b> · Просрочено {row.overdue}</b>}
  </small>;
}

/** Chair and deputy: every leader in one list, those with overdue work first. */
export function LeaderSummary({ board }: { board: Board }) {
  const rows = board.leaders ?? [];
  if (!rows.length) return null;
  const title = (roles: string[]) => board.positions.filter(p => roles.includes(p.key)).map(p => p.title.split(" — ")[0]).join(", ");
  return <details>
    <summary>Руководители · сводка <b>{rows.length}</b></summary>
    <small>Сроки, отчёты и минимумы считаются по задачам и отчётам с даты назначения. Качество и развитие команды оцениваете вы.</small>
    {rows.map(r => <div key={r.id} className="h1era-goal">
      <div className="h1era-pair"><b>{r.name}</b><span>{r.score === null ? "Оценки нет" : `${r.score}% · ${r.status}`}</span></div>
      <small>{title(r.roles)}</small><br />
      <Figures row={r} />
    </div>)}
  </details>;
}

function TaskList({ label, items }: { label: string; items: TeamMember["tasks"]["week"] }) {
  return <details><summary>{label} <b>{items.length}</b></summary>
    {items.length === 0 ? <p>Задач нет.</p> : items.map(t => <div className="h1era-pair" key={t.id}>
      <span>{t.title}</span>{t.due && <small>{localDate(t.due)}, {localTime(t.due)}</small>}
    </div>)}
  </details>;
}

function NewTask({ member, refresh }: { member: TeamMember; refresh: () => void }) {
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  return <details><summary>Поставить задачу</summary>
    <form onSubmit={async e => {
      e.preventDefault();
      const form = e.currentTarget;
      const data = new FormData(form);
      setBusy(true);
      try {
        await goalsApi.teamTask(member.id, { title: String(data.get("title")).trim(),
          description: String(data.get("description") ?? "").trim(), deadline: String(data.get("deadline")) });
        form.reset();
        setStatus("Задача поставлена. Заместитель получит уведомление в личном чате.");
        refresh();
      } catch {
        setStatus("Не удалось поставить задачу. Проверьте название и срок: он должен быть в будущем.");
      } finally { setBusy(false); }
    }}>
      <label>Задача<input name="title" required minLength={3} maxLength={255} /></label>
      <label>Подробности<textarea name="description" maxLength={2000} /></label>
      <label>Срок по Еревану<input name="deadline" type="datetime-local" required /></label>
      <button type="submit" disabled={busy}>Поставить</button>
      {status && <p role="status">{status}</p>}
    </form>
  </details>;
}

/** Department head: the deputy's current work, latest weekly report and a way to assign a task. */
export function DeputyPanel({ board, refresh }: { board: Board; refresh: () => void }) {
  if (!board.team?.length) return null;
  return <>{board.team.map(m => <details key={m.id}>
    <summary>Мой заместитель · {m.name}</summary>
    <small>{m.title}</small><br />
    <Figures row={m.stats} />
    <TaskList label="Задачи на неделю" items={m.tasks.week} />
    <TaskList label="Ожидают согласования" items={m.tasks.review} />
    <TaskList label="Просроченные" items={m.tasks.late} />
    <h4>Последний отчёт</h4>
    {m.report ? <>
      <small>Неделя с {localDate(m.report.start)}</small>
      <p>{m.report.result || "Без итога"}</p>
      {m.report.next.length > 0 && <p>Дальше · {m.report.next.join(" · ")}</p>}
      {m.report.help && <p>Нужна помощь · {m.report.help}</p>}
    </> : <p>Отчётов пока нет.</p>}
    <NewTask member={m} refresh={refresh} />
  </details>)}</>;
}
