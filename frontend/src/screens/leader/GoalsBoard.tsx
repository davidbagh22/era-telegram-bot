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
  ["week", "Задачи на неделю"], ["month", "Задачи на текущий месяц"],
  ["review", "Ожидают согласования"], ["late", "Просроченные задачи"],
  ["completed", "Мои достижения"],
] as const;

// Department deputies have no separate approved targets: their scope is agreed with the head.
const DEPUTY_SCOPE = "Участок работы и задачи согласуются с руководителем департамента.";

function Responsibilities({ positions }: { positions: Board["positions"] }) {
  return <>{positions.map(p => <div key={p.key}>
    <h4>{p.title}</h4>
    {p.goals.length ? <ul>{p.goals.map(goal => <li key={goal}>{goal}</li>)}</ul> : <p>{DEPUTY_SCOPE}</p>}
  </div>)}</>;
}

function Titles({ items }: { items: string[] }) {
  return items.length ? <ul>{items.map((title, i) => <li key={i}>{title}</li>)}</ul> : <p>Пока нет записей.</p>;
}

type Props = { onReport?: () => void; onTask?: (id: number) => void; standalone?: boolean };

export function GoalsBoard({ onReport, onTask, standalone }: Props) {
  const { data, refresh, failed, denied } = useGoals2027(goalsApi.dashboard, true);
  const [showAll, setShowAll] = useState(false);
  if (denied) return standalone ? <p role="status">Для просмотра целей нужно действующее назначение.</p> : null;
  if (!data) return failed ? <button type="button" onClick={refresh}>Повторить загрузку целей</button> : standalone ? <p role="status">Загружаем цели…</p> : null;
  const { assessment, cohort } = data;
  return <section aria-label="Цели руководства" className="h1era-stack">
    <Card className="h1era h1era-lead">
      <div className="h1era-pair"><span className="h1era-kicker">ЭРА · Цели руководства</span>
        <small>{localDate(data.as_of)}, {localTime(data.as_of)}</small>
      </div>
      <h2>Первое полугодие 2027</h2>
      <small>1 января — 30 июня</small>
      <p>Сформировать самостоятельную команду руководителей и помочь большему числу участников запустить собственный проект.</p>
      <div className="h1era-pair h1era-total"><b>Общий прогресс команды</b><strong>{data.progress}%</strong></div>
      <progress value={data.progress} max={100} aria-label="Общий прогресс команды" />
      {data.indicators.map(({ key, label, value, minimum }) => <div className="h1era-indicator" key={key}>
        <div className="h1era-pair"><span>{key === "leaders" ? "Впервые возглавили проект" : label}</span>
          <b>{number(value)} / {number(minimum)}</b>
        </div>
        <progress aria-label={label} max={minimum} value={Math.min(value, minimum)} />
      </div>)}
      <small>Среднее выполнение семи минимумов. По каждому направлению учитываем до 100%.</small>
    </Card>

    <Card className="h1era">
      <div className="h1era-pair"><h3>Моя эффективность</h3><strong>{assessment ? number(assessment.score) + "%" : "—"}</strong></div>
      <p>{assessment?.status ?? "Оценки пока нет"}</p>
      <details><summary>Как считается оценка</summary>
        {data.weights.map(w => <div className="h1era-pair" key={w.key}>
          <span>{w.label}</span><b>{assessment ? assessment.ratings[w.key] + " из 100 · " : ""}вес {w.weight}%</b>
        </div>)}
        <small>90–100% — высокая эффективность. От 75% — хороший результат. От 60% — требуется улучшение. Ниже 60% — индивидуальный разбор.</small>
        <small>Оценку видите только вы, Давид и Елена.</small>
      </details>
      <details><summary>Мои цели на полугодие</summary>
        <Responsibilities positions={data.positions.filter(p => data.roles.includes(p.key))} />
      </details>
      {lists.map(([key, label]) => <details key={key}>
        <summary>{label} <b>{data.tasks[key].length}</b></summary>
        {data.tasks[key].length === 0 && <p>Задач нет.</p>}
        {data.tasks[key].map(t => <div className="h1era-pair" key={t.id}>
          {onTask ? <button type="button" onClick={() => onTask(t.id)}>{t.title}</button> : <span>{t.title}</span>}
          {t.due && <small>{localDate(t.due)}, {localTime(t.due)}</small>}
        </div>)}
      </details>)}
      <details><summary>Мой отчёт</summary>
        <Week board={data} refresh={refresh} />
        {onReport && <button type="button" onClick={onReport}>Перейти к «Пульсу недели»</button>}
        <Titles items={data.reports.map(r => localDate(r.start) + " · " + (r.title || "Отчёт отправлен"))} />
      </details>
      <details><summary>Моё портфолио</summary><Titles items={data.portfolio} /><ExportMine /></details>
      <DeputyPanel board={data} refresh={refresh} />
    </Card>

    <Card className="h1era">
      <h3>Команда</h3>
      <details><summary>Общие цели</summary>
        <p>Минимум обязателен. Цель показывает, к какому результату стремимся.</p>
        <div className="h1era-pair"><b>Факт</b><b>Минимум / Цель</b></div>
        {data.goals.map(g => <div key={g.key} className="h1era-goal">
          <span>{g.label}</span>
          <div className="h1era-pair"><b>{g.value === null ? "Нет данных" : number(g.value) + g.unit}</b>
            <span>{number(g.minimum)}{g.unit} / {number(g.target)}{g.unit}</span>
          </div>
        </div>)}
      </details>
      {data.area_tasks && <details><summary>Задачи департаментов и направлений <b>{data.area_tasks.length}</b></summary>
        <small>Их видят все руководители. Личные задачи видит только сам человек.</small>
        {data.area_tasks.length === 0 && <p>Открытых задач нет.</p>}
        {data.area_tasks.map(t => <div className="h1era-goal" key={t.id}>
          <span>{t.title}</span>
          <small>{[t.area, t.who, t.status, t.due && `до ${localDate(t.due)}, ${localTime(t.due)}`].filter(Boolean).join(" · ")}</small>
        </div>)}
      </details>}
      {data.annual && <details><summary>Годовой календарь 2027</summary>
        {data.annual.map(a => <div key={a.key} className="h1era-pair">
          <span>{a.title}</span>
          <b>{a.fact === null ? `план ${a.target}` : `${a.fact} из ${a.target} · ${Math.round(a.fact * 100 / a.target)}%`}</b>
        </div>)}
      </details>}
      <details><summary>Структура и обязанности</summary>
        {data.positions.map(p => <details key={p.key}><summary>{p.title}</summary>
          {p.goals.length ? <Titles items={p.goals} /> : <p>{DEPUTY_SCOPE}</p>}</details>)}
      </details>
      {data.appointments && <AppointmentEditor board={data} refresh={refresh} />}
      {data.routes?.length > 0 && <DepartmentTask routes={data.routes} />}
      {data.departments && <DepartmentChats items={data.departments} available={!!data.delivery_available}
        pickerBot={data.picker_bot} refresh={refresh} />}
      <details><summary>Календарь</summary>
        <small>Ближайшие даты по Еревану</small>
        {data.calendar.length === 0 && <p>Полугодие завершено.</p>}
        {data.calendar.slice(0, showAll ? undefined : 6).map(item =>
          <div className="h1era-pair" key={item.date + item.title}><span>{item.title}</span><b>{localDate(item.date)}</b></div>)}
        {data.calendar.length > 6 && <button type="button" onClick={() => setShowAll(!showAll)}>
          {showAll ? "Свернуть" : "Все даты полугодия"}
        </button>}
      </details>
      <details><summary>Проекты <b>{data.projects.length}</b></summary>
        <small>Подтверждённые результаты за полугодие</small><Titles items={data.projects} />
      </details>
      <details><summary>Протоколы</summary>
        <Minutes board={data} refresh={refresh} />
      </details>
      <details><summary>Аналитика</summary>
        <h4>Первые 90 дней в ЭРА</h4>
        {cohort ? <>
          <p>Новичков с завершённым периодом наблюдения — {cohort.size}</p>
          <div className="h1era-pair">Выполнили первую задачу <b>{cohort.first}</b></div>
          <div className="h1era-pair">Выполнили вторую задачу <b>{cohort.second}</b></div>
          <div className="h1era-pair">Возглавили проект <b>{cohort.led}</b></div>
        </> : <p>Пока нет данных. Здесь появятся результаты новичков, у которых прошли первые 90 дней в ЭРА.</p>}
      </details>
      {data.weekly && <details><summary>Отчёты недели</summary>
        {data.weekly.map((w, i) => <div key={i}>
          <b>{w.name}</b><p>{w.result || "Отчёт пока не поступил"}</p>
          {w.next.length > 0 && <p>Дальше · {w.next.join(" · ")}</p>}
          {w.help && <p>Нужна помощь · {w.help}</p>}
        </div>)}
      </details>}
      <LeaderSummary board={data} />
      {data.can_review && <ReviewEditor board={data} />}
      {data.roles.includes("chair") && <OutcomeEditor refresh={refresh} />}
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
