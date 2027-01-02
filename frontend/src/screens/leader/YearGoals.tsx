import { type CSSProperties, useEffect, useState } from "react";
import { yearApi } from "../../api/client";
import { CountUp } from "../../components/CountUp";
import { number, useGoals2027 } from "../../hooks/useGoals2027";
import { selectionHaptic } from "../../telegram/webApp";
import type { YearBoard, YearGoal } from "../../types/yearGoals";
import { GoalSheet, NewGoalSheet } from "./GoalSheet";
import "./yearGoals.css";

const MONTH = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"];
const at = (part: number) => ({ "--at": Math.min(Math.max(part, 0), 1) }) as CSSProperties;
const share = (goal: YearGoal, value: number) => (value - goal.start) / (goal.target - goal.start);
const of = (goal: YearGoal) => `из ${number(goal.target)}${goal.unit && ` ${goal.unit}`}`;

/** Filled part is the fact, the thin mark is where the plan is today. */
export function GoalBar({ goal }: { goal: YearGoal }) {
  return <div className="era-year-bar" role="progressbar" aria-label={goal.title} aria-valuemin={goal.start} aria-valuemax={goal.target}
    aria-valuenow={Math.min(Math.max(goal.value, goal.start), goal.target)} aria-valuetext={`${number(goal.value)} ${of(goal)}`}>
    <i style={at(share(goal, goal.value))} />
    {goal.state !== "done" && <u style={at(share(goal, goal.expected))} />}
  </div>;
}

export function monthText(goal: YearGoal) {
  if (goal.state === "done") return "Цель года выполнена";
  const month = MONTH[new Date().getMonth()];
  return goal.month > 0 ? `До конца ${month} нужно ещё ${number(goal.month)}` : `План до конца ${month} выполнен`;
}

const tempo = (value: number) => value >= 75 ? "Сильный темп" : value >= 50 ? "Рабочий темп" : "Нужно ускориться";

function Index({ index }: { index: YearBoard["index"] }) {
  const [open, setOpen] = useState(false);
  const [ready, setReady] = useState(false);
  // The handle travels from zero once, when the figure appears.
  useEffect(() => { const frame = requestAnimationFrame(() => setReady(true)); return () => cancelAnimationFrame(frame); }, []);
  const { value, week } = index;
  return <div className="era-year-index">
    <button type="button" aria-expanded={open} aria-controls="era-index-parts" onClick={() => { selectionHaptic(); setOpen(o => !o); }}>
      <span className="era-year-head"><span><b>Коэффициент ЭРА</b><small>{value === null ? "Пока мало данных" : tempo(value)}
        {!!week && <em data-down={week < 0 || undefined}>{week > 0 ? "+" : "−"}{Math.abs(week)} за неделю</em>}</small></span>
        <strong>{value === null ? "–" : <CountUp value={value} seenKey="era:index" />}<small>из 100</small></strong></span>
      <span className="era-year-slider" role="meter" aria-label="Коэффициент ЭРА" aria-valuemin={0} aria-valuemax={100} aria-valuenow={value ?? 0}
        style={at(ready ? (value ?? 0) / 100 : 0)}><i /><u /></span>
      <span className="era-year-more">{open ? "Свернуть" : "Из чего складывается"}</span>
    </button>
    <div id="era-index-parts" className="era-year-parts" data-open={open || undefined} aria-hidden={!open}>
      <div>{index.parts.map(p => <div key={p.key} className="era-year-part">
        <span><b>{p.label}</b><b>{p.value === null ? "нет данных" : p.value}</b></span>
        <div className="era-year-bar" aria-hidden="true"><i style={at((p.value ?? 0) / 100)} /></div>
        <small>{p.fact && `${p.fact.charAt(0).toUpperCase()}${p.fact.slice(1)}. `}{p.about} Вес {p.weight}%.</small>
      </div>)}</div>
    </div>
  </div>;
}

function Row({ goal, onOpen }: { goal: YearGoal; onOpen: () => void }) {
  return <button type="button" className="era-year-row" onClick={onOpen}>
    <span><b>{goal.title}</b><small>{goal.area}{goal.lead && !goal.mine && ` · ${goal.lead}`}{goal.draft && " · предложение"}</small></span>
    <span><b>{number(goal.value)}</b><small>из {number(goal.target)}</small></span>
    <GoalBar goal={goal} />
  </button>;
}

/** The year on one card above the tasks: how ERA works, the common counter, and everybody's own goal. */
export function YearGoals() {
  const { data, refresh, failed, denied } = useGoals2027(yearApi.board);
  const [focus, setFocus] = useState<number | null>(null);
  const [adding, setAdding] = useState<string | null>(null);
  if (denied) return null;
  if (!data) return failed ? <button type="button" onClick={refresh}>Повторить загрузку целей</button>
    : <div className="era-year era-year-wait" role="status" aria-label="Загружаем цели" />;
  const main = data.goals.find(g => g.owner === "chair");
  const rest = data.goals.filter(g => g !== main);
  const mine = rest.filter(g => g.mine), others = rest.filter(g => !g.mine);
  const show = (goal: YearGoal) => { selectionHaptic(); setFocus(goal.id); };
  const rows = (goals: YearGoal[]) => <div className="era-year-list">{goals.map(g => <Row key={g.id} goal={g} onOpen={() => show(g)} />)}</div>;
  const free = (own: boolean) => data.missing.filter(m => m.mine === own).map(m =>
    <button type="button" key={m.owner} className="era-year-empty" onClick={() => setAdding(m.owner)}>
      <span>{m.area}<small>Цели на год пока нет</small></span><b>Поставить</b></button>);
  return <section className="era-year" aria-label="Общие цели">
    <Index index={data.index} />
    {main && <div className="era-year-main">
      <small>Общая цель команды на {data.year} год</small>
      <button type="button" className="era-year-big" onClick={() => show(main)}>
        <span>{main.title}</span>
        <span className="era-year-do"><strong><CountUp value={main.value} seenKey={`era:goal:${main.id}`} /><small>{of(main)}</small></strong><i>Добавить</i></span>
        <GoalBar goal={main} />
        <small>{monthText(main)}</small>
      </button>
    </div>}
    {(mine.length > 0 || data.missing.some(m => m.mine)) && <div><h3>Моя цель на год</h3>{rows(mine)}{free(true)}</div>}
    <details><summary>Цели департаментов <b>{others.length}</b></summary>
      {rows(others)}{free(false)}
      {data.can_confirm && <button type="button" onClick={() => setAdding("chair")}>Новая цель</button>}
      <a href="#/goals-2027">Первое полугодие и отчёт</a>
    </details>
    <GoalSheet goal={data.goals.find(g => g.id === focus)} confirm={data.can_confirm} refresh={refresh} onClose={() => setFocus(null)} />
    <NewGoalSheet owner={adding} owners={data.can_confirm ? data.owners : data.missing} refresh={refresh} onClose={() => setAdding(null)} />
  </section>;
}
