import { useState } from "react";
import { goalsApi } from "../../api/client";
import { Card } from "../../components/Card";
import { localDate, localTime, number, useGoals2027 } from "../../hooks/useGoals2027";
import type { Board } from "../../types/goals2027";
import { Minutes, Week } from "./CouncilAndWeek";
import { DepartmentChats, DepartmentTask } from "./DepartmentChats";
import { AppointmentEditor, OutcomeEditor, ReviewEditor } from "./GoalsEditors";
import { DeputyPanel, LeaderSummary } from "./TeamPanels";
import "../goals2027.css";

const lists = [
  ["week", "На этой неделе"], ["month", "В этом месяце"], ["review", "На проверке"], ["late", "Просрочено"],
] as const;

// Department deputies have no separate approved targets: their scope is agreed with the head.
const DEPUTY_SCOPE = "Готовых целей нет: заместителю задачи даёт руководитель.";

function Responsibilities({ positions }: { positions: Board["positions"] }) {
  return <>{positions.map(p => <div key={p.key}>
    <h4>{p.title}</h4>
    {p.goals.length ? <ul>{p.goals.map(goal => <li key={goal}>{goal}</li>)}</ul> : <p>{DEPUTY_SCOPE}</p>}
  </div>)}</>;
}

function Titles({ items }: { items: string[] }) {
  return items.length ? <ul>{items.map((title, i) => <li key={i}>{title}</li>)}</ul> : <p>Пока нет записей.</p>;
}

/** Four counters; the list opens only for the one that is tapped. */
function MyTasks({ tasks, onTask }: { tasks: Board["tasks"]; onTask?: (id: number) => void }) {
  const [open, setOpen] = useState<typeof lists[number][0] | null>(null);
  const items = open ? tasks[open] : [];
  return <>
    <div className="h1era-tiles">{lists.map(([key, label]) =>
      <button type="button" key={key} disabled={!tasks[key].length} aria-pressed={open === key}
        data-late={(key === "late" && tasks.late.length > 0) || undefined} onClick={() => setOpen(open === key ? null : key)}>
        <strong>{tasks[key].length}</strong><span>{label}</span>
      </button>)}
    </div>
    {items.map(t => <div className="h1era-pair" key={t.id}>
      {onTask ? <button type="button" onClick={() => onTask(t.id)}>{t.title}</button> : <span>{t.title}</span>}
      {t.due && <small>{localDate(t.due)}, {localTime(t.due)}</small>}
    </div>)}
  </>;
}

type Props = { onReport?: () => void; onTask?: (id: number) => void; standalone?: boolean };

export function GoalsBoard({ onReport, onTask, standalone }: Props) {
  const { data, refresh, failed, denied } = useGoals2027(goalsApi.dashboard, true);
  const [showAll, setShowAll] = useState(false);
  if (denied) return standalone ? <p role="status">Для просмотра целей нужно действующее назначение.</p> : null;
  if (!data) return failed ? <button type="button" onClick={refresh}>Повторить загрузку целей</button> : standalone ? <p role="status">Загружаем цели…</p> : null;
  const { assessment, cohort } = data;
  const chair = data.roles.includes("chair");
  return <section aria-label="Цели руководства" className="h1era-stack">
    <Card className="h1era h1era-lead">
      <div className="h1era-pair"><h2>Первое полугодие 2027</h2><strong>{data.progress}%</strong></div>
      <progress value={data.progress} max={100} aria-label="Общий прогресс команды" />
      <div className="h1era-grid">{data.indicators.map(({ key, label, value, minimum }) => <div className="h1era-figure" key={key}>
        <b>{number(value)} <small>из {number(minimum)}</small></b>
        <span>{key === "leaders" ? "Впервые возглавили проект" : label}</span>
        <progress aria-label={label} max={minimum} value={Math.min(value, minimum)} />
      </div>)}</div>
      <details><summary>Все цели и план на год</summary>
        <small>Минимум обязателен. Цель показывает, к какому результату стремимся.</small>
        {data.goals.map(g => <div key={g.key} className="h1era-goal">
          <span>{g.label}</span>
          <div className="h1era-pair"><b>{g.value === null ? "Нет данных" : number(g.value) + g.unit}</b>
            <span>минимум {number(g.minimum)}{g.unit}, цель {number(g.target)}{g.unit}</span>
          </div>
        </div>)}
        {data.annual && <>
          <h4>План на 2027 год</h4>
          {data.annual.map(a => <div key={a.key} className="h1era-pair">
            <span>{a.title}</span><b>{a.fact === null ? `план ${a.target}` : `${a.fact} из ${a.target}`}</b>
          </div>)}
        </>}
      </details>
    </Card>

    <Card className="h1era">
      <h3>Мои задачи</h3>
      <MyTasks tasks={data.tasks} onTask={onTask} />
      {(assessment || !chair) && <div className="h1era-pair"><span>Моя эффективность</span>
        <b>{assessment ? `${number(assessment.score)}% · ${assessment.status}` : "Оценки пока нет"}</b></div>}
      <details><summary>Мой отчёт</summary>
        <Week board={data} refresh={refresh} />
        {onReport && <button type="button" onClick={onReport}>Перейти к «Пульсу недели»</button>}
        {data.reports.length > 0 && <Titles items={data.reports.map(r => localDate(r.start) + " · " + (r.title || "Отчёт отправлен"))} />}
      </details>
      <details><summary>Мои цели и результаты</summary>
        <Responsibilities positions={data.positions.filter(p => data.roles.includes(p.key))} />
        {(assessment || !chair) && <>
          <h4>Как считается оценка</h4>
          {data.weights.map(w => <div className="h1era-pair" key={w.key}>
            <span>{w.label}</span><b>{assessment ? assessment.ratings[w.key] + " из 100 · " : ""}вес {w.weight}%</b>
          </div>)}
          <small>От 90% высокая эффективность, от 75% хороший результат, от 60% требуется улучшение, ниже 60% индивидуальный разбор. Оценку видите только вы, Давид и Елена.</small>
        </>}
        {data.tasks.completed.length > 0 && <><h4>Выполнено</h4><Titles items={data.tasks.completed.map(t => t.title)} /></>}
        {data.portfolio.length > 0 && <><h4>Портфолио</h4><Titles items={data.portfolio} /></>}
        <ExportMine />
      </details>
      <DeputyPanel board={data} refresh={refresh} />
    </Card>

    <Card className="h1era">
      <h3>Команда</h3>
      <LeaderSummary board={data} />
      {data.can_review && <ReviewEditor board={data} />}
      {data.weekly && data.weekly.length > 0 && <details><summary>Отчёты недели <b>{data.weekly.filter(w => w.result).length} из {data.weekly.length}</b></summary>
        {data.weekly.map((w, i) => <div key={i}>
          <b>{w.name}</b><p>{w.result || "Отчёт пока не поступил"}</p>
          {w.next.length > 0 && <p>Дальше · {w.next.join(" · ")}</p>}
          {w.help && <p>Нужна помощь · {w.help}</p>}
        </div>)}
      </details>}
      <details><summary>Протоколы Совета</summary>
        <Minutes board={data} refresh={refresh} />
      </details>
      {data.projects.length > 0 && <details><summary>Завершённые проекты <b>{data.projects.length}</b></summary>
        <Titles items={data.projects} />
      </details>}
      {cohort && <details><summary>Новички за первые 90 дней <b>{cohort.size}</b></summary>
        <div className="h1era-pair"><span>Выполнили первую задачу</span><b>{cohort.first}</b></div>
        <div className="h1era-pair"><span>Выполнили вторую задачу</span><b>{cohort.second}</b></div>
        <div className="h1era-pair"><span>Возглавили проект</span><b>{cohort.led}</b></div>
      </details>}
    </Card>

    {data.calendar.length > 0 && <Card className="h1era">
      <h3>Ближайшие даты</h3>
      {data.calendar.slice(0, showAll ? undefined : 3).map(item =>
        <div className="h1era-pair" key={item.date + item.title}><span>{item.title}</span><b>{localDate(item.date)}</b></div>)}
      {data.calendar.length > 3 && <button type="button" onClick={() => setShowAll(!showAll)}>
        {showAll ? "Свернуть" : `Все даты полугодия · ${data.calendar.length}`}
      </button>}
    </Card>}

    <Card className="h1era">
      <details><summary>{chair ? "Настройки и обязанности" : "Обязанности и чаты"}</summary>
        <details><summary>Обязанности по должностям</summary>
          {data.positions.map(p => <details key={p.key}><summary>{p.title}</summary>
            {p.goals.length ? <Titles items={p.goals} /> : <p>{DEPUTY_SCOPE}</p>}</details>)}
        </details>
        {data.appointments && <AppointmentEditor board={data} refresh={refresh} />}
        {data.routes?.length > 0 && <DepartmentTask routes={data.routes} />}
        {data.departments && <DepartmentChats items={data.departments} available={!!data.delivery_available}
          pickerBot={data.picker_bot} refresh={refresh} />}
        {chair && <OutcomeEditor refresh={refresh} />}
      </details>
    </Card>
  </section>;
}


function ExportMine() {
  const [state, setState] = useState("");
  const [busy, setBusy] = useState(false);
  return <p>
    <button type="button" disabled={busy} onClick={async () => {
      setBusy(true);
      try {
        const year = new Date().getFullYear();
        const r = await goalsApi.exportMine(`${year}-01-01`, `${year}-12-31`);
        setState(`Отправлено в личный чат: PDF и Excel (${r.tasks} задач).`);
      } catch {
        setState("Не удалось отправить. Проверьте, что бот не заблокирован, и попробуйте снова.");
      } finally {
        setBusy(false);
      }
    }}>Выгрузить PDF и Excel в личный чат</button>
    {state && <small role="status"> {state}</small>}
  </p>;
}
