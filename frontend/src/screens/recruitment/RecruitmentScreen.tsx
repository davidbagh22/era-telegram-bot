import { useCallback, useEffect, useRef, useState } from "react";
import { Card } from "../../components/Card";
import type { Buttons, Candidate, Dashboard, Extension, Person, Preview, ReviewQueue, Vacancy } from "../../types/recruitment2027";
import { recruitment } from "./api";
import "./recruitment.css";
import {
  Answers, campaignTitle, criteria, failure, formatDate, isOpen, localDate, recommendation, scoreTotal,
  statusTitle, toISO, useAction,
} from "./shared";

type JobView = { screen: "menu" } | { screen: "department"; key: string } | { screen: "card" | "terms" | "apply"; role: Vacancy };

export function RecruitmentScreen() {
  const [board, setBoard] = useState<Dashboard | null>(null);
  const [error, setError] = useState("");
  const [job, setJob] = useState<JobView>({ screen: "menu" });
  const [view, setView] = useState<"jobs" | "selection" | "campaign">("jobs");
  const load = useCallback(() => {
    recruitment.board().then(data => { setBoard(data); setError(""); }).catch(e => setError(failure(e)));
  }, []);
  useEffect(load, [load]);
  if (!board) return error ? <p role="alert">{error} <button type="button" onClick={load}>Повторить</button></p> : <p>Загружаем набор…</p>;
  const c = board.campaign;
  const role = (key: string) => board.roles.find(r => r.key === key)!;
  const open = (key: string) => setJob({ screen: "card", role: role(key) });
  return <div className="recruitment-2027">
    <Card>
      <h2>Набор в руководящую команду «ЭРЫ» 2027</h2>
      {c ? <p>{campaignTitle[c.status]} · заявки до {formatDate(c.closes)} по Еревану</p> : <p>Набор ещё не открыт.</p>}
      {(board.reviewer || board.chair) && <nav>
        <button type="button" aria-pressed={view === "jobs"} onClick={() => setView("jobs")}>Должности</button>
        <button type="button" aria-pressed={view === "selection"} onClick={() => setView("selection")}>Отбор</button>
        {board.chair && <button type="button" aria-pressed={view === "campaign"} onClick={() => setView("campaign")}>Набор</button>}
      </nav>}
    </Card>
    {view === "jobs" && <>
      {board.mine.length > 0 && job.screen === "menu" && <Card><h3>Мои заявки</h3>{board.mine.map(a => <MyApplication key={a.id} board={board} id={a.id} onDone={load}
        onContinue={() => setJob({ screen: "apply", role: role(a.position) })} />)}</Card>}
      {job.screen === "menu" && <Card>
        <h3>Выбери должность</h3>
        {board.menu.length === 0 && <p>Сейчас приём заявок закрыт.</p>}
        {board.menu.map(item => <button type="button" key={item.label} className="block" onClick={() =>
          item.positions.length === 1 && !role(item.positions[0]).deputy_of && !["projects", "external", "community"].includes(item.positions[0])
            ? open(item.positions[0]) : setJob({ screen: "department", key: item.positions[0].replace(/_dep$/, "") })}>{item.label}</button>)}
      </Card>}
      {job.screen === "department" && <Card>
        <h3>{role(job.key).section}</h3>
        {[job.key, job.key + "_dep"].filter(k => board.menu.some(m => m.positions.includes(k))).map(k =>
          <button type="button" key={k} className="block" onClick={() => open(k)}>{k.endsWith("_dep") ? "Заместитель" : "Руководитель"}</button>)}
        <button type="button" onClick={() => setJob({ screen: "menu" })}>Назад</button>
      </Card>}
      {job.screen === "card" && <RoleCardView role={job.role} board={board}
        onApply={() => setJob({ screen: "apply", role: job.role })} onTerms={() => setJob({ screen: "terms", role: job.role })}
        onAll={() => setJob({ screen: "menu" })} />}
      {job.screen === "terms" && <Card>
        <Terms role={job.role} />
        {isOpen(board, job.role.key) && !current(board, job.role.key).some(a => a.status !== "draft") &&
          <button type="button" onClick={() => setJob({ screen: "apply", role: job.role })}>Подать заявку</button>}
        <button type="button" onClick={() => setJob({ screen: "card", role: job.role })}>К описанию</button>
      </Card>}
      {job.screen === "apply" && <Apply board={board} role={job.role} onClose={() => { setJob({ screen: "menu" }); load(); }} />}
    </>}
    {view === "selection" && <Selection board={board} />}
    {view === "campaign" && board.chair && <Launch board={board} onDone={load} />}
  </div>;
}

/** The user's applications for one position in the current campaign; earlier campaigns never block a new one. */
function current(board: Dashboard, key: string) {
  return board.mine.filter(a => a.campaign_id === board.campaign?.id && a.position === key && a.status !== "withdrawn");
}

function RoleCardView({ role, board, onApply, onTerms, onAll }: {
  role: Vacancy; board: Dashboard; onApply: () => void; onTerms: () => void; onAll: () => void;
}) {
  const c = role.card;
  const campaign = board.campaign;
  const own = current(board, role.key);
  const sent = own.find(a => a.status !== "draft");
  const draft = own.find(a => a.status === "draft");
  return <Card>
    <h3>{c.title}</h3>
    <p><small>{c.meta}</small></p>
    {c.quote && <p><em>{c.quote}</em></p>}
    {c.intro && <p>{c.intro}</p>}
    {c.note && <p>{c.note}</p>}
    {c.goals.length > 0 && <><h4>{c.goals_title}</h4><ul>{c.goals.map(g => <li key={g}>{g}</li>)}</ul></>}
    {c.work && <><h4>Как будет устроена работа</h4><p>{c.work}</p></>}
    {sent ? <p><strong>Заявка №{sent.number} уже подана.</strong> Статус — в разделе «Мои заявки».</p>
      : isOpen(board, role.key) && <button type="button" onClick={onApply}>{draft ? "Продолжить анкету" : "Подать заявку"}</button>}
    <button type="button" onClick={onTerms}>Условия и задание</button>
    <button type="button" onClick={onAll}>Все должности</button>
    {campaign?.status === "open" && campaign.positions.includes(role.key) && <Recommend campaignId={campaign.id} position={role.key} />}
  </Card>;
}

function Terms({ role }: { role: Vacancy }) {
  const c = role.card;
  return <>
    <h3>Условия работы</h3><p>{c.conditions}</p>
    <h4>Что нужно согласовать с председателем</h4><p>{c.approvals}</p><p>{c.no_guarantee}</p>
    <h4>Практическое задание</h4>{c.practice.split("\n\n").map(p => <p key={p}>{p}</p>)}
    <p>На ответ — <strong>48 часов с момента выдачи задания</strong>. Объём — до одной страницы. Сейчас можно просто ознакомиться с заданием.</p>
  </>;
}

function MyApplication({ board, id, onDone, onContinue }: {
  board: Dashboard; id: number; onDone: () => void; onContinue: () => void;
}) {
  const a = board.mine.find(x => x.id === id)!;
  const [text, setText] = useState(a.practice);
  const act = useAction();
  const role = board.roles.find(r => r.key === a.position);
  const draft = a.status === "draft";
  return <div className="r27-mine">
    <strong>{role?.title}</strong>
    <p><small>{draft ? "Черновик · ответов " + a.answers.filter(x => x.trim()).length + " из " + board.questions.length
      : `Заявка №${a.number} · ${statusTitle[a.status]}${a.submitted_at ? " · подана " + formatDate(a.submitted_at) : ""}`}</small></p>
    {draft && a.campaign_id === board.campaign?.id && isOpen(board, a.position) && <button type="button" onClick={onContinue}>Продолжить анкету</button>}
    {!draft && <details><summary>Мои ответы</summary><Answers questions={board.questions} answers={a.answers} /></details>}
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
  const existing = current(board, role.key).find(a => a.status === "draft");
  const limit = board.answer_limit;
  const [answers, setAnswers] = useState<string[]>(existing?.answers ?? board.questions.map(() => ""));
  const [name, setName] = useState(existing?.applicant_name || board.me.name);
  const [revision, setRevision] = useState<number | undefined>(existing ? existing.revision : undefined);
  const [step, setStep] = useState<"form" | "review" | "done">("form");
  const [terms, setTerms] = useState(false);
  const [consent, setConsent] = useState(false);
  const [reserve, setReserve] = useState(existing?.reserve_consent ?? false);
  const [saved, setSaved] = useState("");
  const [number, setNumber] = useState("");
  const [dirty, setDirty] = useState(false);
  const act = useAction();
  const cid = board.campaign!.id;
  const tooLong = answers.findIndex(a => a.length > limit);
  const missing = answers.map((a, i) => (!a.trim() && i < 9 ? i + 1 : 0)).filter(Boolean);
  const payload = (submit: boolean) => ({ campaign_id: cid, answers, revision, name, submit, terms, consent, reserve_consent: reserve });
  // Edits made while a save is in flight keep the form dirty and are saved next with the new revision.
  const edits = useRef(0);
  const persist = useCallback(async () => {
    const version = edits.current;
    const result = await recruitment.submit(role.key, payload(false));
    setRevision(result.revision);
    if (edits.current === version) {
      setDirty(false);
      setSaved("Черновик сохранён");
    }
  }, [answers, name, reserve, revision, role.key]);
  // Autosave a moment after typing stops. Over-limit text stays on screen and is not sent.
  useEffect(() => {
    if (!dirty || tooLong >= 0 || step !== "form") return;
    const timer = setTimeout(() => { act.run(persist); }, 1500);
    return () => clearTimeout(timer);
  }, [dirty, answers, name, tooLong, step, revision]);
  const change = (i: number, value: string) => {
    const next = [...answers]; next[i] = value; edits.current += 1; setAnswers(next); setDirty(true); setSaved("");
  };
  if (step === "done") return <Card>
    <h3>Заявка №{number} принята</h3>
    <p>{role.title}</p>
    <p>Все ответы сохранены. Следить за отбором можно в разделе «Мои заявки».</p>
    <button type="button" onClick={onClose}>Мои заявки</button>
  </Card>;
  return <Card>
    <h3>Анкета на должность</h3>
    <p><strong>{role.title}</strong></p>
    {step === "form" ? <>
      <label className="r27-field"><span>Имя и фамилия для анкеты</span>
        <input value={name} maxLength={160} onChange={e => { edits.current += 1; setName(e.target.value); setDirty(true); }} />
      </label>
      <p><small>Ник: {board.me.username ? "@" + board.me.username : "не указан"}</small></p>
      {board.questions.map((q, i) => <label key={q} className="r27-field">
        <span className="r27-step">Вопрос {i + 1} из {board.questions.length}{i === 9 ? " · можно пропустить" : ""}</span>
        <span>{q}</span>
        <textarea value={answers[i]} onChange={e => change(i, e.target.value)} aria-invalid={answers[i].length > limit} />
        <small className={answers[i].length > limit ? "r27-count error" : "r27-count"}>
          {answers[i].length} / {limit}{answers[i].length > limit ? " — сократи ответ, текст сохранится после исправления" : ""}
        </small>
      </label>)}
      <button type="button" disabled={act.busy || tooLong >= 0} onClick={() => act.run(persist)}>Оставить черновик</button>
      <button type="button" disabled={act.busy || tooLong >= 0 || missing.length > 0 || !name.trim()}
        onClick={() => act.run(async () => { await persist(); setStep("review"); })}>Проверить анкету</button>
      {missing.length > 0 && <p><small>Осталось ответить: {missing.join(", ")}</small></p>}
    </> : <>
      <p>{name} · {board.me.username ? "@" + board.me.username : "Ник не указан"}</p>
      <Answers questions={board.questions} answers={answers} />
      <Terms role={role} />
      <p>Анкету получит председатель «ЭРЫ» Давид Багдасарян. Данные используются только для отбора.</p>
      <label><input type="checkbox" checked={terms} onChange={e => setTerms(e.target.checked)} /> Принимаю условия работы</label>
      <label><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} /> Согласен на обработку данных для отбора</label>
      <label><input type="checkbox" checked={reserve} onChange={e => setReserve(e.target.checked)} /> Готов войти в кадровый резерв (по желанию)</label>
      <button type="button" onClick={() => setStep("form")}>Изменить ответ</button>
      <button type="button" disabled={act.busy} onClick={() => act.run(async () => { await persist(); onClose(); })}>Оставить черновик</button>
      <button type="button" disabled={act.busy || !terms || !consent} onClick={() => act.run(async () => {
        const result = await recruitment.submit(role.key, payload(true));
        setNumber(result.number);
        setStep("done");
      })}>Отправить заявку</button>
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
      <p>Рассылка участникам: {Object.entries(queue.delivery).map(([k, v]) => `${k} ${v}`).join(" · ") || "нет отправок"}</p>
      {queue.documents && <p>Анкеты председателю: {Object.entries(queue.documents.counts).map(([k, v]) => `${k} — ${v}`).join(" · ") || "пока нет"}
        {!queue.documents.enabled && " · доставка документов выключена"}
        {!queue.documents.recipient_ready && " · получатель не настроен"}
        {Object.keys(queue.documents.reasons).length > 0 && " · причины: " + Object.entries(queue.documents.reasons).map(([k, v]) => `${k} (${v})`).join(", ")}</p>}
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
    <h3>№{item.number} · {item.name} — {role?.title}</h3>
    {board.chair && <p>
      {item.document && <>Документ: {item.document.label} </>}
      <button type="button" disabled={act.busy} onClick={() => act.run(() => recruitment.downloadPdf(item.id))}>Скачать PDF</button>
      {item.document && ["failed", "uncertain"].includes(item.document.status) &&
        <button type="button" disabled={act.busy} onClick={() => act.run(async () => { await recruitment.redeliver(item.id); onDone(); })}>Отправить документ ещё раз</button>}
    </p>}
    <p>{statusTitle[item.status]} · рекомендаций: {item.recommendations} · выполнено задач: {item.completed} · просрочено: {item.late}{item.reserve_consent ? " · согласен на резерв" : ""}</p>
    {board.chair && <Appoint item={item} title={role?.title ?? ""} onDone={onDone} />}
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

/** One confirmed tap: appointment, leader section, tasks and the personal message. */
function Appoint({ item, title, onDone }: { item: Candidate; title: string; onDone: () => void }) {
  const [ask, setAsk] = useState(false);
  const [done, setDone] = useState("");
  const act = useAction();
  if (done) return <p role="status">{done}</p>;
  if (item.status !== "approved") return null;
  if (!ask) return <button type="button" onClick={() => setAsk(true)}>Назначить на должность</button>;
  return <div>
    <p>{item.name} — {title}. Сегодня начнётся срок на один год. Человек получит роль лидера, раздел для руководителей, задачи полугодия и личное сообщение.</p>
    <button type="button" disabled={act.busy} onClick={() => act.run(async () => {
      const result = await recruitment.appoint(item.id);
      setDone("Назначение оформлено, доступ открыт." + (result.department_missing
        ? " Департамента пока нет в структуре ЭРА: право давать задачи его участникам появится, когда вы подключите чат командой /era_chats." : ""));
      onDone();
    })}>Подтвердить назначение</button>
    <button type="button" disabled={act.busy} onClick={() => setAsk(false)}>Отмена</button>
    {act.notice}
  </div>;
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
      <h4>Пост в общий чат ({shown.chat})</h4><Message html={shown.group} buttons={shown.group_buttons} />
      <h4>Личное сообщение</h4><Message html={shown.personal.replace("{name}", board.me.name.split(" ")[0] + ", ")} buttons={shown.personal_buttons} />
      <p>Адресатов: {shown.recipients} · без доступа к боту: {shown.unavailable}</p>
      <p>{board.delivery_enabled ? "Отправка включена." : "Отправка выключена: набор откроется, сообщения останутся в очереди."}</p>
      <label><input type="checkbox" checked={confirm} onChange={e => setConfirm(e.target.checked)} /> Открыть набор и отправить</label>
      <button type="button" disabled={act.busy || !confirm || !shown.can_launch} onClick={() => act.run(async () => { await recruitment.launch(schedule, shown.key); onDone(); })}>Внедрить</button>
    </>}
    {c && ["scheduled", "open"].includes(c.status) && <Extend board={board} onDone={onDone} />}
    {c && c.status !== "closed" && <button type="button" disabled={act.busy} onClick={() => act.run(async () => { await recruitment.cancel(c.id); onDone(); })}>Отменить набор и неотправленные сообщения</button>}
    {act.notice}
  </Card>;
}

// Telegram preview: only <b> is used in recruitment texts; everything else is shown as plain text.
function Message({ html, buttons }: { html: string; buttons: Buttons }) {
  const parts = html.split(/(<b>|<\/b>)/);
  let bold = false;
  return <div className="tg-preview">
    <p style={{ whiteSpace: "pre-wrap" }}>{parts.map((part, i) => {
      if (part === "<b>") { bold = true; return null; }
      if (part === "</b>") { bold = false; return null; }
      return bold ? <strong key={i}>{part}</strong> : <span key={i}>{part}</span>;
    })}</p>
    {buttons.map(row => <div key={row.map(b => b.text).join()}>{row.map(b => <button type="button" disabled key={b.text}>{b.text}</button>)}</div>)}
  </div>;
}

function Extend({ board, onDone }: { board: Dashboard; onDone: () => void }) {
  const c = board.campaign!;
  const missing = board.roles.filter(r => r.vacant && r.key !== "legal" && !c.positions.includes(r.key)).map(r => r.key);
  const [shown, setShown] = useState<Extension | null>(null);
  const [confirm, setConfirm] = useState(false);
  const act = useAction();
  if (missing.length === 0) return null;
  return <div>
    <h4>Добавить должности в текущий набор</h4>
    <p>{missing.map(k => board.roles.find(r => r.key === k)!.title).join(", ")}. Номер набора, сроки и заявки сохранятся. Уже отправленные сообщения не повторяются.</p>
    <button type="button" disabled={act.busy} onClick={() => act.run(async () => { setShown(await recruitment.extend(c.id, missing)); setConfirm(false); })}>Предпросмотр</button>
    {shown && <>
      <Message html={shown.personal.replace("{name}", board.me.name.split(" ")[0] + ", ")} buttons={shown.personal_buttons} />
      <p>Неотправленных приглашений получат новый текст: {shown.queued}</p>
      <label><input type="checkbox" checked={confirm} onChange={e => setConfirm(e.target.checked)} /> Добавить должности</label>
      <button type="button" disabled={act.busy || !confirm} onClick={() => act.run(async () => { await recruitment.extend(c.id, missing, shown.key); onDone(); })}>Подтвердить</button>
    </>}
    {act.notice}
  </div>;
}
