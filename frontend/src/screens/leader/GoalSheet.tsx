import { useCallback, useEffect, useRef, useState } from "react";
import { yearApi } from "../../api/client";
import { BottomSheet } from "../../components/BottomSheet";
import { localDate, number } from "../../hooks/useGoals2027";
import { selectionHaptic, successHaptic } from "../../telegram/webApp";
import type { GoalHistory, YearGoal } from "../../types/yearGoals";
import { field, useStep } from "./spaceShared";
import { GoalBar, monthText } from "./YearGoals";

const DAY = 86_400_000;
const token = () => Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(36)).join("");
const signed = (n: number) => (n > 0 ? "+" : "−") + number(Math.abs(n));
const whole = (text: string) => Number(text.replace(/\D/g, ""));
/** Steps that suit the size of the goal: +1 for partners, +10 000 for views. */
const steps = (goal: YearGoal) => {
  const base = 10 ** Math.max(Math.floor(Math.log10((goal.target - goal.start) / 50)), 0);
  return [base, 5 * base, 10 * base];
};

/** Fact against the plan over the whole year. */
function Chart({ goal, points }: { goal: YearGoal; points: GoalHistory["points"] }) {
  const first = Date.parse(points[0].day), year = points[0].day.slice(0, 4);
  const top = Math.max(goal.target, ...points.map(p => p.value)), low = Math.min(goal.start, ...points.map(p => p.value));
  const x = (day: number) => 4 + 312 * Math.min(Math.max((day - first) / (364 * DAY), 0), 1);
  const y = (value: number) => 92 - 84 * (value - low) / (top - low);
  const now = x(Date.now());
  const path = points.map((p, i) => i ? `H${x(Date.parse(p.day))}V${y(p.value)}` : `M4 ${y(p.value)}`).join("") + `H${now}`;
  return <figure className="era-year-chart">
    <svg viewBox="0 0 320 96" role="img" aria-label={`Рост за ${year} год: сейчас ${number(goal.value)}, по плану на сегодня ${number(goal.expected)}`}>
      <path d={`M4 ${y(goal.start)}L316 ${y(goal.target)}`} data-plan="" />
      <path d={path} data-fact="" />
      <circle cx={now} cy={y(goal.value)} r="4.5" />
    </svg>
    <figcaption><span>1 января</span><span>Пунктир: план {number(goal.target)}</span><span>31 декабря</span></figcaption>
  </figure>;
}

function Fields({ goal }: { goal?: YearGoal }) {
  return <>
    <label>Цель<input name="title" required minLength={3} maxLength={120} defaultValue={goal?.title} placeholder="Например: новые партнёры" /></label>
    <div className="h1era-grid">
      <label>На начало года<input name="start" inputMode="numeric" defaultValue={goal?.start ?? 0} /></label>
      <label>К концу года<input name="target" inputMode="numeric" required defaultValue={goal?.target} /></label>
    </div>
    <label>Что считаем<input name="unit" maxLength={32} defaultValue={goal?.unit} placeholder="партнёров, проектов, встреч" /></label>
  </>;
}
const read = (form: FormData, owner: string) => ({ owner, title: field(form, "title"), unit: field(form, "unit"),
  start: whole(field(form, "start")), target: whole(field(form, "target")) });

function Inside({ goal, confirm, refresh, onClose }: { goal: YearGoal; confirm: boolean; refresh: () => void; onClose: () => void }) {
  const [log, setLog] = useState<GoalHistory | null>(null);
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [closing, setClosing] = useState(false);
  const key = useRef(token());
  const load = useCallback(() => { yearApi.history(goal.id).then(setLog, () => setLog(null)); }, [goal.id]);
  useEffect(load, [load]);
  const step = useStep(useCallback(() => { refresh(); load(); }, [refresh, load]));
  const value = whole(amount);
  const add = async () => {
    if (!await step.run(() => yearApi.add(goal.id, { amount: value, note: note.trim(), token: key.current }), `Добавлено ${signed(value)}. Спасибо!`)) return;
    successHaptic();
    key.current = token();  // the same form sent twice stays one contribution
    setAmount(""); setNote("");
  };
  return <div className="h1era era-year-sheet">
    <div className="era-year-now">
      <strong>{number(goal.value)}<small>из {number(goal.target)}{goal.unit && ` ${goal.unit}`}</small></strong>
      <GoalBar goal={goal} />
      <small>{monthText(goal)}.{goal.forecast !== null && goal.state !== "done" && ` При таком темпе к концу года будет ${number(goal.forecast)}.`}</small>
      {goal.draft && <small>Это предложение. В коэффициент оно войдёт, когда цель утвердят Давид или Елена.</small>}
      {goal.draft && confirm && <button type="button" disabled={step.busy} onClick={() => void step.run(() => yearApi.save(goal, goal.id), "Цель утверждена.")}>Утвердить цель</button>}
    </div>

    <form onSubmit={e => { e.preventDefault(); if (value) void add(); }}>
      <label>Сколько добавилось
        <input className="era-year-amount" inputMode="numeric" autoComplete="off" placeholder="0" maxLength={11} value={amount && number(value)}
          onChange={e => setAmount(whole(e.target.value) ? String(whole(e.target.value)) : "")} /></label>
      <div className="era-year-steps">{steps(goal).map(n => <button type="button" key={n}
        onClick={() => { selectionHaptic(); setAmount(String(value + n)); }}>+{number(n)}</button>)}</div>
      <label>Что сделали<input value={note} maxLength={300} placeholder="Например: встреча в школе № 8" onChange={e => setNote(e.target.value)} /></label>
      {step.notice}
      <button type="submit" className="era-btn-primary" disabled={!value || step.busy}>{step.busy ? "Сохраняем…" : value ? `Добавить ${signed(value)}` : "Укажите число"}</button>
    </form>

    {log && log.entries.length > 0 && <>
      <Chart goal={goal} points={log.points} />
      {log.people.length > 0 && <div><h4>Кто добавил</h4>{log.people.map(p => <div className="h1era-pair" key={p.name}><span>{p.name}</span><b>{signed(p.amount)}</b></div>)}</div>}
      <details><summary>История <b>{log.entries.length}</b></summary>
        <ul className="era-year-log">{log.entries.map(e => <li key={e.id}>
          <b>{signed(e.amount)}</b><span>{e.note || "Без пояснения"}<small>{[e.who, localDate(e.day)].filter(Boolean).join(" · ")}</small></span>
          {e.can_remove && <button type="button" disabled={step.busy} aria-label={`Убрать запись ${signed(e.amount)}`}
            onClick={() => void step.run(() => yearApi.undo(e.id), "Запись убрана.")}>Убрать</button>}
        </li>)}</ul></details>
    </>}
    {goal.synced && <small>Каждый час счётчик сверяется с настоящим числом людей в чате. Ваша запись остаётся в истории.</small>}

    {goal.can_edit && <details><summary>Изменить цель</summary>
      <form key={`${goal.title}${goal.start}${goal.target}${goal.unit}`} onSubmit={e => {
        e.preventDefault();
        const body = read(new FormData(e.currentTarget), goal.owner);
        void step.run(() => yearApi.save(body, goal.id), "Цель сохранена.");
      }}><Fields goal={goal} /><button type="submit" disabled={step.busy}>Сохранить цель</button></form>
      {confirm && (closing ? <button type="button" disabled={step.busy} onClick={async () => {
        if (await step.run(() => yearApi.close(goal.id))) onClose();
      }}>Да, убрать цель и её счётчик</button> : <button type="button" onClick={() => setClosing(true)}>Убрать цель</button>)}
    </details>}
  </div>;
}

export function GoalSheet({ goal, confirm, refresh, onClose }: { goal?: YearGoal; confirm: boolean; refresh: () => void; onClose: () => void }) {
  return <BottomSheet open={!!goal} onClose={onClose} title={goal?.title}>
    {goal && <Inside key={goal.id} goal={goal} confirm={confirm} refresh={refresh} onClose={onClose} />}
  </BottomSheet>;
}

export function NewGoalSheet({ owner, owners, refresh, onClose }: {
  owner: string | null; owners: { owner: string; area: string }[]; refresh: () => void; onClose: () => void;
}) {
  const step = useStep(refresh);
  return <BottomSheet open={owner !== null} onClose={() => { if (!step.busy) onClose(); }} title="Цель на год">
    <form className="h1era era-year-sheet" onSubmit={async e => {
      e.preventDefault();
      const form = new FormData(e.currentTarget);
      if (await step.run(() => yearApi.save(read(form, field(form, "owner"))))) { successHaptic(); onClose(); }
    }}>
      <label>Чья цель<select name="owner" defaultValue={owner ?? ""}>{owners.map(o => <option key={o.owner} value={o.owner}>{o.area}</option>)}</select></label>
      <Fields />
      {step.notice}
      <button type="submit" className="era-btn-primary" disabled={step.busy}>Сохранить цель</button>
    </form>
  </BottomSheet>;
}
