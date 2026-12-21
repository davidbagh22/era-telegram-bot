import { lazy, Suspense, useState } from "react";
import { goalsApi } from "../api/client";
import { Card } from "../components/Card";
import { localDate, localTime, number, useGoals2027 } from "../hooks/useGoals2027";
import "./goals2027.css";

const Board = lazy(() => import("./leader/GoalsBoard").then(m => ({ default: m.GoalsBoard })));
const Recruitment = lazy(() => import("./recruitment/RecruitmentScreen").then(m => ({ default: m.RecruitmentScreen })));

export function CommunityFigures({ onTask }: { onTask?: (id: number) => void }) {
  const { data, failed, denied, refresh } = useGoals2027(goalsApi.community);
  const [open, setOpen] = useState(false);
  const [jobs, setJobs] = useState(false);
  if (denied) return null;
  if (!data) return failed ? <button type="button" onClick={refresh}>Обновить «ЭРА в цифрах»</button> : null;
  const recruitmentButton = <button type="button" aria-expanded={jobs} onClick={() => setJobs(!jobs)}>
    {jobs ? "Свернуть набор" : "Набор в руководящую команду 2027"}
  </button>;
  // Figures are shown to the leadership only; members get just the recruitment entry point.
  if (!data.totals) return <>
    <Card className="h1era">{recruitmentButton}</Card>
    {jobs && <Suspense fallback={<p>Загружаем должности…</p>}><Recruitment /></Suspense>}
  </>;
  const { members, projects, initiatives, leaders } = data.totals;
  const rows = [
    ["Проектов", projects, 77], ["Внешних инициатив", initiatives, 195],
    ["Участников", members, 350], ["Новых руководителей проектов", leaders, 8],
  ] as const;
  return <>
    <Card className="h1era">
      <div className="h1era-pair"><h2>ЭРА в цифрах</h2><small>К 30 июня 2027</small></div>
      <div className="h1era-grid">
        {rows.map(([label, current, target]) => (
          <div className="h1era-figure" key={label}>
            <strong>{number(current)}</strong> <small>из {number(target)}</small>
            <div>{label}</div>
          </div>
        ))}
      </div>
      <div className="h1era-track"><span>Участник</span><span>Активный участник</span><span>Руководитель проекта</span></div>
      <progress value={Math.min(leaders, 8)} max={8} aria-label="Новые руководители проектов" />
      <small>Впервые возглавили проект в 2027 году — {leaders} из 8</small>
      <div className="h1era-pair">
        <small>{failed ? "Последние данные" : "Обновлено"} · {localDate(data.as_of)}, {localTime(data.as_of)}</small>
        {failed && <button type="button" onClick={refresh}>Повторить</button>}
      </div>
      {data.can_open && <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "Свернуть цели руководства" : "Цели руководства"}
      </button>}
      {recruitmentButton}
    </Card>
    {jobs && <Suspense fallback={<p>Загружаем должности…</p>}><Recruitment /></Suspense>}
    {data.can_open && open && <Suspense fallback={<p>Загружаем цели…</p>}><Board onTask={onTask} /></Suspense>}
  </>;
}
