import { useCallback, useEffect, useState } from "react";
import { Card } from "../../components/Card";
import type { Candidate, Dashboard, Person, Preview, ReviewQueue, Vacancy } from "../../types/recruitment2027";
import { recruitment } from "./api";
import {
  Answers, campaignTitle, criteria, failure, formatDate, isOpen, localDate, recommendation, scoreTotal,
  statusTitle, toISO, useAction,
} from "./shared";

export function RecruitmentScreen() {
  const [board, setBoard] = useState<Dashboard | null>(null);
  const [error, setError] = useState("");
  const [role, setRole] = useState<Vacancy | null>(null);
  const [view, setView] = useState<"jobs" | "selection" | "campaign">("jobs");
  const load = useCallback(() => {
    recruitment.board().then(data => { setBoard(data); setError(""); }).catch(e => setError(failure(e)));
  }, []);
  useEffect(load, [load]);
  if (!board) return error ? <p role="alert">{error} <button type="button" onClick={load}>Повторить</button></p> : <p>Загружаем набор…</p>;
  const c = board.campaign;
  return <div className="recruitment-2027">
    <Card>
      <h2>Набор в команду ЭРА 2027</h2>
      {c ? <p>{campaignTitle[c.status]} · заявки до {formatDate(c.closes)} по Еревану</p> : <p>Набор ещё не открыт. Карточки должностей доступны для ознакомления.</p>}
      {(board.reviewer || board.chair) && <nav>
        <button type="button" aria-pressed={view === "jobs"} onClick={() => setView("jobs")}>Должности</button>
        <button type="button" aria-pressed={view === "selection"} onClick={() => setView("selection")}>Отбор</button>
        {board.chair && <button type="button" aria-pressed={view === "campaign"} onClick={() => setView("campaign")}>Внедрить</button>}
      </nav>}
    </Card>
    {view === "jobs" && <>
      {board.mine.length > 0 && <Card><h3>Мои заявки</h3>{board.mine.map(a => <MyApplication key={a.id} board={board} id={a.id} onDone={load} />)}</Card>}
      {role ? <Apply board={board} role={role} onClose={() => { setRole(null); load(); }} /> :
        board.roles.map(v => <Card key={v.key}>
          <h3>{v.title}</h3>
          <p>{v.vacant ? "Свободна" : "Занята"} · {v.hours} ч в неделю</p>
          <ul>{v.goals.map(g => <li key={g}>{g}</li>)}</ul>
          <p><small>{v.limits}</small></p>
          <p><small>Практическое задание: {v.practice}</small></p>
          {isOpen(board, v.key) && <button type="button" onClick={() => setRole(v)}>Подать заявку</button>}
          {c?.status === "open" && c.positions.includes(v.key) && <Recommend campaignId={c.id} position={v.key} />}
        </Card>)}
    </>}
    {view === "selection" && <Selection board={board} />}
    {view === "campaign" && board.chair && <Launch board={board} onDone={load} />}
  </div>;
}

function MyApplication({ board, id, onDone }: { board: Dashboard; id: number; onDone: () => void }) {
  const a = board.mine.find(x => x.id === id)!;
  const [text, setText] = useState(a.practice);
  const act = useAction();
  const role = board.roles.find(r => r.key === a.position);
  return <div>
    <strong>{role?.title}</strong> — {statusTitle[a.status]}
    {a.feedback && <p>{a.feedback}</p>}
    {a.interview_at && <p>Собеседование: {formatDate(a.interview_at)}</p>}
    {a.status === "interview" && a.practice_due && <>
      <p>Практическое задание до {formatDate(a.practice_due)}: {role?.practice}</p>
      <textarea value={text} maxLength={4000} onChange={e => setText(e.target.value)} aria-label="Ответ на практическое задание" />
      <button type="button" disabled={act.busy || !text.trim()} onClick={() => act.run(async () => { await recruitment.practice(a.id, text); onDone(); })}>Отправить задание</button>
    </>}
    {!["withdrawn", "appointed", "rejected"].includes(a.status) &&
      <button type="button" disabled={act.busy} onClick={() => act.run(async () => { await recruitment.withdraw(a.id); onDone(); })}>Отозвать</button>}
    {act.notice}
  </div>;
}

function Apply({ board, role, onClose }: { board: Dashboard; role: Vacancy; onClose: () => void }) {
  const existing = board.mine.find(a => a.position === role.key && a.status === "draft");
  const [answers, setAnswers] = useState<string[]>(existing?.answers ?? board.questions.map(() => ""));
  const [review, setReview] = useState(false);
  const [terms, setTerms] = useState(false);
  const [consent, setConsent] = useState(false);
  const [reserve, setReserve] = useState(existing?.reserve_consent ?? false);
  const [saved, setSaved] = useState("");
  const act = useAction();
  const cid = board.campaign!.id;
  const save = (submit: boolean) => act.run(async () => {
    await recruitment.submit(role.key, { campaign_id: cid, answers, submit, terms, consent, reserve_consent: reserve });
    if (submit) onClose(); else setSaved("Черновик сохранён");
  });
  return <Card>
    <h3>Заявка: {role.title}</h3>
    {!review ? <>
      {board.questions.map((q, i) => <label key={q}>{i + 1}. {q}
        <textarea value={answers[i]} maxLength={2000} onChange={e => { const next = [...answers]; next[i] = e.target.value; setAnswers(next); setSaved(""); }} />
      </label>)}
      <button type="button" disabled={act.busy} onClick={() => save(false)}>Сохранить черновик</button>
      <button type="button" onClick={() => setReview(true)}>Проверить ответы</button>
    </> : <>
      <Answers questions={board.questions} answers={answers} />
      <p><small>{role.terms}</small></p>
      <label><input type="checkbox" checked={terms} onChange={e => setTerms(e.target.checked)} /> Ознакомлен с обязанностями, нагрузкой, оценкой, отчётностью, правилами чатов, конфиденциальностью и ограничениями</label>
      <label><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} /> Согласен на обработку данных только для отбора</label>
      <label><input type="checkbox" checked={reserve} onChange={e => setReserve(e.target.checked)} /> Согласен на кадровый резерв</label>
      <button type="button" onClick={() => setReview(false)}>Изменить ответы</button>
      <button type="button" disabled={act.busy || !terms || !consent} onClick={() => save(true)}>Отправить заявку</button>
    </>}
    <button type="button" onClick={onClose}>Закрыть</button>
    {saved && <p role="status">{saved}</p>}
    {act.notice}
  </Card>;
}

function Recommend({ campaignId, position }: { campaignId: number; position: string }) {
  const [q, setQ] = useState("");
  const [people, setPeople] = useState<Person[]>([]);
  const [done, setDone] = useState("");
  const act = useAction();
  return <details>
    <summary>Рекомендовать участника</summary>
    <input value={q} placeholder="Имя или фамилия" onChange={e => setQ(e.target.value)} />
    <button type="button" disabled={act.busy || q.trim().length < 2} onClick={() => act.run(async () => setPeople(await recruitment.people(q)))}>Найти</button>
    {people.map(p => <button type="button" key={p.id} disabled={act.busy} onClick={() => act.run(async () => {
      await recruitment.recommend(campaignId, position, p.id); setDone(`Приглашение для ${p.name} отправится один раз.`);
    })}>{p.name}</button>)}
    {done && <p role="status">{done}</p>}
    {act.notice}
  </details>;
}

function Selection({ board }: { board: Dashboard }) {
  const [queue, setQueue] = useState<ReviewQueue | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => { recruitment.queue().then(setQueue).catch(e => setError(failure(e))); }, []);
  useEffect(load, [load]);
  if (!queue) return error ? <p role="alert">{error}</p> : <p>Загружаем очередь…</p>;
  const act = { exportReview: recruitment.exportReview };
  return <>
    <Card>
      <h3>Очередь отбора</h3>
      <p>Доставка: {Object.entries(queue.delivery).map(([k, v]) => `${k} ${v}`).join(" · ") || "нет отправок"}</p>
      <button type="button" onClick={() => act.exportReview()}>Выгрузить Excel</button>
    </Card>
    {queue.items.length === 0 && <p>Заявок пока нет.</p>}
    {queue.items.map(item => <CandidateCard key={item.id} board={board} item={item} onDone={load} />)}
  </>;
}

function CandidateCard({ board, item, onDone }: { board: Dashboard; item: Candidate; onDone: () => void }) {
  const init = item.scores.length === 7 ? [item.scores[0], item.scores[1], item.scores[2], item.scores[3], 0, 0, 0, item.scores[5], item.scores[6]] : criteria.map(() => 0);
  const [scores, setScores] = useState<number[]>(init);
  // Saved practice points cannot be split back into three marks: keep them unless the marks are edited.
  const savedPractice = item.scores.length === 7 ? item.scores[4] : null;
  const [marksTouched, setMarksTouched] = useState(savedPractice === null);
  const [notes, setNotes] = useState(item.notes);
  const [feedback, setFeedback] = useState(item.feedback);
  const [interview, setInterview] = useState(item.interview_at ? localDate(item.interview_at) : "");
  const act = useAction();
  const role = board.roles.find(r => r.key === item.position);
  const send = (status: "interview" | "recommended" | "reserve" | "rejected" | "approved") => act.run(async () => {
    const [g, m, i, p, c, f, b, t, a] = scores;
    await recruitment.assess(item.id, {
      status, scores: [g, m, i, p, marksTouched ? 0 : savedPractice ?? 0, t, a],
      practice_marks: marksTouched ? [c, f, b] : undefined, notes, feedback,
      interview_at: interview ? toISO(interview) : undefined,
    });
    onDone();
  });
  if (item.recused) return <Card><strong>{item.name}</strong> — {role?.title}. Вы взяли самоотвод.</Card>;
  const total = marksTouched ? scoreTotal(scores) : Math.round(scores[0] + scores[1] + scores[2] + scores[3] + (savedPractice ?? 0) + scores[7] + scores[8]);
  return <Card>
    <h3>{item.name} — {role?.title}</h3>
    <p>{statusTitle[item.status]} · рекомендаций: {item.recommendations} · выполнено задач: {item.completed} · просрочено: {item.late}{item.reserve_consent ? " · согласен на резерв" : ""}</p>
    <Answers questions={board.questions} answers={item.answers} />
    {item.practice && <p><strong>Практика:</strong> {item.practice}</p>}
    {criteria.map(([label, top], index) => <label key={label}>{label} (0–{top})
      <input type="number" min={0} max={top} value={scores[index]} onChange={e => {
        const next = [...scores]; next[index] = Math.max(0, Math.min(top, Number(e.target.value) || 0)); setScores(next);
        if (index >= 4 && index <= 6) setMarksTouched(true);
      }} />
    </label>)}
    <p>Итог: {total} — {recommendation(total)}</p>
    <label>Собеседование <input type="datetime-local" value={interview} onChange={e => setInterview(e.target.value)} /></label>
    <label>Заметки отбора <textarea value={notes} onChange={e => setNotes(e.target.value)} /></label>
    <label>Личный ответ кандидату <textarea value={feedback} onChange={e => setFeedback(e.target.value)} /></label>
    <div>
      <button type="button" disabled={act.busy} onClick={() => send("interview")}>Собеседование и задание</button>
      <button type="button" disabled={act.busy} onClick={() => send("recommended")}>Рекомендовать</button>
      <button type="button" disabled={act.busy || !feedback.trim()} onClick={() => send("reserve")}>В резерв</button>
      {board.chair && <>
        <button type="button" disabled={act.busy || !feedback.trim()} onClick={() => send("approved")}>Одобрить</button>
        <button type="button" disabled={act.busy || !feedback.trim()} onClick={() => send("rejected")}>Отказать с пояснением</button>
      </>}
      <button type="button" disabled={act.busy} onClick={() => act.run(async () => { await recruitment.assess(item.id, { recused: true }); onDone(); })}>Самоотвод</button>
    </div>
    {act.notice}
  </Card>;
}

function Launch({ board, onDone }: { board: Dashboard; onDone: () => void }) {
  const vacant = board.roles.filter(r => r.vacant && r.key !== "legal").map(r => r.key);
  const [positions, setPositions] = useState<string[]>(vacant);
  const [opens, setOpens] = useState("2027-01-11T10:00");
  const [closes, setCloses] = useState("2027-01-20T21:00");
  const [shown, setShown] = useState<Preview | null>(null);
  const [confirm, setConfirm] = useState(false);
  const act = useAction();
  const schedule = { opens: toISO(opens), closes: toISO(closes), positions };
  const toggle = (key: string) => { setShown(null); setPositions(p => p.includes(key) ? p.filter(x => x !== key) : [...p, key]); };
  const c = board.campaign;
  return <Card>
    <h3>Подготовить и внедрить набор</h3>
    {board.roles.map(r => <label key={r.key}><input type="checkbox" checked={positions.includes(r.key)} onChange={() => toggle(r.key)} /> {r.title} {r.vacant ? "" : "(занята)"}</label>)}
    <label>Открытие <input type="datetime-local" value={opens} onChange={e => { setOpens(e.target.value); setShown(null); }} /></label>
    <label>Закрытие <input type="datetime-local" value={closes} onChange={e => { setCloses(e.target.value); setShown(null); }} /></label>
    <button type="button" disabled={act.busy || !positions.length} onClick={() => act.run(async () => { setShown(await recruitment.preview(schedule)); setConfirm(false); })}>Предпросмотр</button>
    {shown && <>
      <h4>Пост в общий чат ({shown.chat})</h4><pre>{shown.group}</pre>
      <h4>Личное сообщение</h4><pre>{shown.personal}</pre>
      <p>Адресатов: {shown.recipients} · без доступа к боту: {shown.unavailable}</p>
      <p>{board.delivery_enabled ? "Отправка включена." : "Отправка выключена: набор откроется, сообщения останутся в очереди."}</p>
      <label><input type="checkbox" checked={confirm} onChange={e => setConfirm(e.target.checked)} /> Открыть набор и отправить</label>
      <button type="button" disabled={act.busy || !confirm || !shown.can_launch} onClick={() => act.run(async () => { await recruitment.launch(schedule, shown.key); onDone(); })}>Внедрить</button>
    </>}
    {c && c.status !== "closed" && <button type="button" disabled={act.busy} onClick={() => act.run(async () => { await recruitment.cancel(c.id); onDone(); })}>Отменить набор и неотправленные сообщения</button>}
    {act.notice}
  </Card>;
}
