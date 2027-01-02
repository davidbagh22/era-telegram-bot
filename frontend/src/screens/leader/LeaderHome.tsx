import { useState } from "react";
import { spaceApi } from "../../api/client";
import { Card } from "../../components/Card";
import { SkeletonList } from "../../components/Skeleton";
import { useGoals2027 } from "../../hooks/useGoals2027";
import { selectionHaptic } from "../../telegram/webApp";
import type { SpaceTask } from "../../types/leaderSpace";
import { GiveTask } from "./GiveTask";
import { TaskRow, TaskSheet, waits } from "./TaskSheet";
import "../goals2027.css";
import "./leaderSpace.css";

const SHOWN = 3;
type Props = { goalsEnabled?: boolean; admin: boolean; onTask?: (id: number) => void };

const openPanel = (admin: boolean) => { window.location.hash = admin ? "#/admin" : "#/leader"; };

/** Leaders without a 2027 appointment still get their panel in one tap. */
function Door({ admin }: { admin: boolean }) {
  return <Card className="h1era era-home-desk">
    <h2>Панель руководителя</h2>
    <p>Задания, люди и события вашей зоны.</p>
    <button type="button" className="era-btn-primary" onClick={() => openPanel(admin)}>Открыть панель</button>
  </Card>;
}

/** The first thing a leader sees: what waits for them, one button to give work, one tap to answer. */
export function LeaderHome({ goalsEnabled, admin, onTask }: Props) {
  return goalsEnabled ? <Panel admin={admin} onTask={onTask} /> : <Door admin={admin} />;
}

function Panel({ admin, onTask }: Omit<Props, "goalsEnabled">) {
  const { data, refresh, failed, denied } = useGoals2027(spaceApi.board);
  const [focus, setFocus] = useState<number | null>(null);
  const [giving, setGiving] = useState(false);
  const [to] = useState<number[]>([]);
  if (denied) return <Door admin={admin} />;
  if (!data) return failed ? <Card className="h1era era-home-desk"><h2>Панель руководителя</h2><p>Не получилось загрузить задания.</p>
    <button type="button" onClick={refresh}>Повторить</button></Card>
    : <div role="status" aria-label="Загружаем панель руководителя"><SkeletonList count={2} /></div>;

  const me = data.leaders.find(p => p.me);
  // The same rule as «Все» in the space: the half-year plan of other positions is in their own windows.
  const open = data.tasks.filter(t => t.open && (!t.position || t.for_me || waits(t)));
  // Heads answer for everybody, other leaders for their own work and for what they gave.
  const mine = data.can.personal ? open : open.filter(t => t.for_me || t.from_me);
  const waiting = open.filter(waits), late = mine.filter(t => t.late);
  const byDue = (a: SpaceTask, b: SpaceTask) => (a.due ?? "9").localeCompare(b.due ?? "9");
  const first = [...new Set([...waiting.sort(byDue), ...late.sort(byDue), ...open.filter(t => t.for_me && t.status !== "Ждёт проверки").sort(byDue)])].slice(0, SHOWN);
  const unit = (key: string | null) => data.units.find(u => u.key === key)?.title;
  const linked = data.tasks.find(t => t.id === focus);
  const all = () => { window.location.hash = "#/space"; };

  return <Card className="h1era era-home-desk" aria-label="Панель руководителя">
    <div><h2>Панель руководителя</h2>{me && <small>{me.posts.join(", ")}</small>}</div>
    <button type="button" className="era-home-stats" onClick={all} aria-label={`Все задания. Ждут вас: ${waiting.length}, просрочено: ${late.length}, в работе: ${mine.length}`}>
      <span data-tone={waiting.length ? "decide" : undefined}><b>{waiting.length}</b>Ждут вас</span>
      <span data-tone={late.length ? "late" : undefined}><b>{late.length}</b>Просрочено</span>
      <span><b>{mine.length}</b>{data.can.personal ? "Всего в работе" : "Мои в работе"}</span>
    </button>
    {first.length > 0 ? <div className="era-desk-list">{first.map(t =>
      <TaskRow key={t.id} task={t} unit={unit(t.unit)} onOpen={() => { selectionHaptic(); setFocus(t.id); }} />)}</div>
      : <p>Срочного нет.</p>}
    <button type="button" className="era-btn-primary" onClick={() => setGiving(true)}>Дать задание</button>
    <button type="button" className="era-home-all" onClick={all}>Все задания и люди</button>
    <TaskSheet task={linked} unit={linked && unit(linked.unit)} refresh={refresh} onClose={() => setFocus(null)} onTask={onTask} />
    <GiveTask space={data} open={giving} to={to} onClose={() => setGiving(false)} refresh={refresh} />
  </Card>;
}
