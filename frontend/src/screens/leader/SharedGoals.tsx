import { useCallback, useEffect, useState } from "react";
import { ApiError, goalsApi } from "../../api/client";
import { number } from "../../hooks/useGoals2027";
import type { GoalsSummary } from "../../types/goals2027";

const FIRST = 4;
const LABEL: Record<string, string> = {
  members: "Участники", active: "Активные", projects: "Проекты", initiatives: "Инициативы",
};

/** What the whole team works for, right above the tasks. Everything else opens with one tap. */
export function SharedGoals() {
  const [data, setData] = useState<GoalsSummary | null>(null);
  const [state, setState] = useState<"wait" | "failed" | "denied">("wait");
  const load = useCallback(() => {
    setState("wait");
    goalsApi.summary().then(setData, error => setState(error instanceof ApiError && [403, 404].includes(error.status) ? "denied" : "failed"));
  }, []);
  useEffect(load, [load]);
  if (!data) return state === "failed" ? <button type="button" onClick={load}>Повторить загрузку целей</button>
    : state === "wait" ? <div className="era-goals era-goals-wait" role="status" aria-label="Загружаем цели" /> : null;
  const until = new Date(data.until + "T12:00:00Z").toLocaleDateString("ru-RU", { day: "numeric", month: "long" });
  return <section className="era-goals" aria-label="Общие цели">
    <div className="h1era-pair"><div><h3>Общие цели</h3><small>Весь состав, до {until}</small></div><strong>{data.progress}%</strong></div>
    <progress value={data.progress} max={100} aria-label="Общий прогресс команды" />
    <div className="h1era-grid">{data.goals.slice(0, FIRST).map(g => <div className="h1era-figure" key={g.key}>
      <b>{g.value === null ? "–" : number(g.value) + g.unit}</b><small>из {number(g.minimum)}{g.unit}</small>
      <span>{LABEL[g.key] ?? g.label}</span>
      <progress aria-label={g.label} max={g.minimum} value={Math.min(g.value ?? 0, g.minimum)} />
    </div>)}</div>
    <details><summary>Все цели{data.mine.length > 0 && " и моя часть"}</summary>
      {data.goals.slice(FIRST).map(g => <div key={g.key} className="h1era-goal">
        <span>{g.label}</span>
        <div className="h1era-pair"><b>{g.value === null ? "Нет данных" : number(g.value) + g.unit}</b>
          <span>из {number(g.minimum)}{g.unit}</span></div>
      </div>)}
      {data.mine.filter(p => p.goals.length > 0).map(p => <div key={p.key}>
        <h4>{p.title}</h4><ul>{p.goals.map(goal => <li key={goal}>{goal}</li>)}</ul></div>)}
      <a href="#/goals-2027">Подробный отчёт по целям</a>
    </details>
  </section>;
}
