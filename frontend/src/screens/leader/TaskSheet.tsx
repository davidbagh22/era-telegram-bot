import { useCallback, useEffect, useRef, useState } from "react";
import { spaceApi } from "../../api/client";
import { BottomSheet } from "../../components/BottomSheet";
import { InitialsAvatar } from "../../components/InitialsAvatar";
import { selectionHaptic, successHaptic } from "../../telegram/webApp";
import { pluralRu } from "../../utils/plural";
import type { SpaceAction, SpaceNote, SpaceTask } from "../../types/leaderSpace";
import { PersonPicker, picker, useStep, when } from "./spaceShared";

/** Somebody waits for this person's answer. */
const DECIDE: SpaceAction[] = ["accept", "approve", "move_yes"];
export const waits = (task: SpaceTask) => task.actions.some(a => DECIDE.includes(a));

/** One tap is enough. */
const TAP: Partial<Record<SpaceAction, string>> = {
  approve: "Принять результат", accept: "Взять в работу", move_yes: "Согласиться на новый срок",
};
/** Needs words: the same field at the bottom is used for all of them. */
const WRITE: Partial<Record<SpaceAction, { label: string; hint: string; send: string; optional?: boolean; date?: boolean; wordless?: boolean }>> = {
  comment: { label: "Сообщение", hint: "Вопрос или ответ", send: "Отправить" },
  done: { label: "Сдать результат", hint: "Что сделано, ссылка на результат", send: "Сдать результат" },
  return: { label: "Вернуть", hint: "Что доработать", send: "Вернуть на доработку" },
  decline: { label: "Не могу взять", hint: "Почему не получится", send: "Отказаться" },
  move_no: { label: "Оставить срок", hint: "Комментарий, если нужен", send: "Оставить прежний срок", optional: true },
  ask_move: { label: "Попросить перенос", hint: "Почему нужен перенос", send: "Попросить перенос", date: true },
  move: { label: "Изменить срок", hint: "", send: "Сохранить новый срок", optional: true, date: true, wordless: true },
};
const EVENT: Partial<Record<SpaceAction, string>> = {
  accept: "берёт в работу", approve: "принимает результат", assign: "передаёт задание", team_add: "добавляет в команду",
  team_remove: "убирает из команды", move: "меняет срок", move_yes: "соглашается на новый срок", remind: "напоминает о задании",
  cancel: "отменяет задание", move_no: "оставляет прежний срок", ask_move: "просит перенести срок",
};
const TAG: Partial<Record<SpaceAction, string>> = { done: "Результат", return: "На доработку", decline: "Отказ" };
const PHRASES = ["Принято, делаю", "Сделаю сегодня", "Нужна помощь"];
/** These answers may carry a photo or a document. */
const FILES: SpaceAction[] = ["comment", "done", "return"];
const MAX_FILE = 10 * 1024 * 1024;
const PAUSE = 3 * 3_600_000;

function Who({ name, size = "sm" }: { name: string | null; size?: "sm" | "md" }) {
  const [first = "?", last] = (name ?? "?").split(" ");
  return <InitialsAvatar firstName={first} lastName={last} size={size} />;
}

const state = (task: SpaceTask) => task.late ? "late" : waits(task) ? "decide" : task.open ? "work" : "closed";

export function TaskRow({ task, unit, onOpen }: { task: SpaceTask; unit?: string; onOpen: () => void }) {
  const person = task.for_me ? task.author : task.who;
  return <button type="button" className="era-desk-row era-task-row" data-state={state(task)} onClick={onOpen}>
    <Who name={person} />
    <span><b>{task.title}</b>
      <small>{[task.for_me ? task.author && `от: ${task.author}` : task.who ?? `${unit ?? ""}, ждёт назначения`,
        task.due && `до ${when(task.due)}`.replace(/ /g, "\u00a0"), task.kind === "request" && "просьба", task.personal && "лично",
        task.places && `команда ${task.team.length} из ${task.places}`].filter(Boolean).join(" · ")}</small></span>
    <span className="era-desk-load"><i data-tone={task.late ? "late" : task.status === "Ждёт проверки" || task.move ? "review" : undefined}>
      {task.move ? "Просят перенос" : task.status}</i>
      {task.replies > 0 && <small aria-label={`Сообщений: ${task.replies}`}>{task.replies} {pluralRu(task.replies, "ответ", "ответа", "ответов")}</small>}</span>
  </button>;
}

/** A picture is shown in place, everything else arrives in the bot chat, where a phone can open it. */
function Attachment({ id, file }: { id: number; file: NonNullable<SpaceNote["file"]> }) {
  const [url, setUrl] = useState<string | null>(null);
  const [big, setBig] = useState(false);
  const [sent, setSent] = useState<"" | "busy" | "done" | "failed">("");
  const [plain, setPlain] = useState(!file.image);
  useEffect(() => {
    if (!file.image) return;
    let live = true, made = "";
    spaceApi.picture(id, file.key).then(u => { made = u; if (live) setUrl(u); else URL.revokeObjectURL(u); }, () => { if (live) setPlain(true); });
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [id, file.key, file.image]);
  const toChat = async () => {
    setSent("busy");
    try { await spaceApi.toChat(id, file.key); successHaptic(); setSent("done"); } catch { setSent("failed"); }
  };
  if (!plain) return <button type="button" className="era-talk-photo" data-big={big || undefined} aria-expanded={big} aria-label={big ? "Уменьшить фото" : "Увеличить фото"} onClick={() => setBig(!big)}>
    {url ? <img src={url} alt={file.name} /> : <span className="era-skeleton" role="status" aria-label="Загружаем фото" />}</button>;
  return <button type="button" className="era-talk-file" disabled={sent === "busy" || sent === "done"} onClick={() => void toChat()}>
    <b>{file.name}</b><small role="status">{{ "": "Прислать в чат бота", busy: "Отправляем…", done: "✓ Уже в чате бота", failed: "Не получилось, попробуйте ещё раз" }[sent]}</small></button>;
}

function Talk({ id, items }: { id: number; items: SpaceNote[] }) {
  return <ol className="era-talk" aria-label="Переписка по заданию">
    {items.map((n, i) => EVENT[n.kind]
      ? <li key={n.at + i} data-kind="event">{n.me ? "Вы" : n.who}: {EVENT[n.kind]}{n.text && `. ${n.text}`}<time>{when(n.at)}</time></li>
      : <li key={n.at + i} data-me={n.me || undefined} data-kind={n.kind}>
        <small>{[n.me ? null : n.who, TAG[n.kind]].filter(Boolean).join(" · ")}</small>
        {n.file && <Attachment id={id} file={n.file} />}{n.text && !(n.file && n.text === "результат в файле") && <p>{n.text}</p>}<time>{when(n.at)}</time></li>)}
  </ol>;
}

/** Unsent words survive closing the sheet. */
const drafts = new Map<number, string>();

type Props = { task?: SpaceTask; unit?: string; refresh: () => void; onClose: () => void; onTask?: (id: number) => void };

export function TaskSheet({ task, unit, refresh, onClose, onTask }: Props) {
  return <BottomSheet open={!!task} onClose={onClose} title={task?.title}>
    {task && <TaskBody key={task.id} task={task} unit={unit} refresh={refresh} onTask={onTask} />}
  </BottomSheet>;
}

/** Everything about one task: what to do, what was said, and one place to answer. */
function TaskBody({ task, unit, refresh, onTask }: Omit<Props, "onClose" | "task"> & { task: SpaceTask }) {
  const [items, setItems] = useState<SpaceNote[] | null>(null);
  const [lost, setLost] = useState(false);
  const [heavy, setHeavy] = useState(false);
  const [mode, setMode] = useState<SpaceAction>("comment");
  const [text, setText] = useState(drafts.get(task.id) ?? "");
  const [date, setDate] = useState(task.due ? picker(task.due) : "");
  const [pick, setPick] = useState<SpaceAction | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const step = useStep(refresh);
  const plain = !task.native;
  const load = useCallback(async () => {
    if (plain) { setItems([]); return; }
    try { setItems((await spaceApi.talk(task.id)).items); setLost(false); } catch { setLost(true); }
  }, [task.id, plain]);
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => { if (!document.hidden) void load(); }, 20_000);
    return () => window.clearInterval(timer);
  }, [load]);
  useEffect(() => { drafts.set(task.id, text); }, [task.id, text]);

  const can = (a: SpaceAction) => task.actions.includes(a);
  const now: SpaceAction = can(mode) ? mode : "comment";
  const write = WRITE[now]!;
  const send = async (action: SpaceAction, body: object = {}, done = "") => {
    const ok = await step.run(() => spaceApi.act(task.id, { action, ...body }), done);
    if (ok) { successHaptic(); setPick(null); void load(); }
    return ok;
  };
  const choose = (next: SpaceAction) => {
    selectionHaptic();
    setPick(null);
    setMode(now === next ? "comment" : next);
    if (!WRITE[next]?.wordless) input.current?.focus();
  };
  const attach = FILES.includes(now);
  const submit = async () => {
    if (file && attach) {
      const ok = await step.run(() => spaceApi.file(task.id, now, text.trim(), file));
      if (!ok) return;
      successHaptic(); void load();
      drafts.delete(task.id); setText(""); setFile(null); setMode("comment");
      return;
    }
    const body = { ...(write.wordless ? {} : { text: text.trim() }), ...(write.date ? { deadline: date } : {}) };
    const sent = await send(now, body);
    if (!sent) return;
    // The sheet may be closed already: the sent words must not come back as a draft.
    if (!write.wordless) { drafts.delete(task.id); setText(""); }
    setMode("comment");
  };
  const ready = (write.optional || text.trim().length > 0 || (attach && !!file)) && (!write.date || !!date);
  const taps = DECIDE.filter(can);
  const modes = (Object.keys(WRITE) as SpaceAction[]).filter(a => a !== "comment" && a !== "move" && can(a));
  const pinged = !!task.pinged && Date.now() - Date.parse(task.pinged) < PAUSE;
  // Tasks from before the conversation existed keep their answer.
  const old = task.answer && items && !items.some(n => n.kind === "done" || n.kind === "decline") ? task.answer : null;
  const manage = (["move", "assign", "team_add", "team_remove", "cancel"] as SpaceAction[]).filter(can);

  return <div className="h1era era-task">
    <div className="era-task-facts">
      <span className="era-task-who"><Who name={task.who} /><span><b>{task.who ?? "Ждёт назначения"}</b><small>{task.author ? `от: ${task.author}` : unit}</small></span></span>
      <span className="era-desk-load"><i data-tone={task.late ? "late" : task.status === "Ждёт проверки" ? "review" : undefined}>{task.status}</i>
        {task.due && <small>до {when(task.due)}</small>}</span>
    </div>
    {task.unreached && <p role="status" className="era-task-move">Последнее сообщение до {task.who ?? "исполнителя"} не дошло. Скорее всего, бот закрыт. Напишите лично.</p>}
    {task.text !== task.title && <p className="era-space-text">{task.text}</p>}
    {(task.points > 0 || task.team.length > 0) && <small>{[task.team.length > 0 && `Команда: ${task.team.map(p => p.name).join(", ")}`,
      task.points > 0 && `${task.points} баллов каждому`].filter(Boolean).join(" · ")}</small>}
    {task.move && <p className="era-task-move">Просят перенести на {when(task.move.to)}. {task.move.why}</p>}

    {items === null && !lost ? <div className="era-skeleton era-talk-wait" role="status" aria-label="Загружаем переписку" />
      : items && items.length > 0 && <Talk id={task.id} items={items} />}
    {lost && <button type="button" onClick={() => void load()}>Повторить загрузку переписки</button>}
    {old && <p className="era-space-text">Ответ: {old}</p>}

    {taps.length > 0 && <div className="era-space-actions">{taps.map(a =>
      <button type="button" key={a} className="era-btn-primary" disabled={step.busy} onClick={() => void send(a)}>{TAP[a]}</button>)}</div>}
    {(can("remind") || can("daily")) && <div className="era-task-remind">
      {can("remind") && <button type="button" disabled={step.busy || pinged} onClick={() => void send("remind", {}, "Напоминание отправлено.")}>
        {pinged ? `Напомнили в ${when(task.pinged!).slice(-5)}` : "Напомнить сейчас"}</button>}
      {can("daily") && <button type="button" role="switch" aria-checked={task.daily} disabled={step.busy} onClick={() => void send("daily")}>{task.daily && "✓ "}Каждое утро</button>}
    </div>}

    {can("comment") && <form className="era-task-answer" onSubmit={e => { e.preventDefault(); if (ready) void submit(); }}>
      {modes.length > 0 && <div className="era-feed-chips" role="group" aria-label="Что отправить">
        {modes.map(a => <button type="button" key={a} aria-pressed={now === a} disabled={step.busy} onClick={() => choose(a)}>{WRITE[a]!.label}</button>)}</div>}
      {write.date && <label>Новый срок по Еревану<input type="datetime-local" required value={date} onChange={e => setDate(e.target.value)} /></label>}
      {task.for_me && now === "comment" && !text && !items?.some(n => n.me) && <div className="era-feed-chips" role="group" aria-label="Быстрый ответ">
        {PHRASES.map(p => <button type="button" key={p} onClick={() => { setText(p); input.current?.focus(); }}>{p}</button>)}</div>}
      {attach && file && <div className="era-task-attached"><span>{file.name}</span>
        <button type="button" disabled={step.busy} onClick={() => setFile(null)} aria-label="Убрать файл">✕</button></div>}
      {heavy && <p role="status">Файл больше 10 МБ. Отправьте его в чате бота или пришлите ссылку.</p>}
      <div className="era-task-field" data-attach={attach || undefined} data-inline={now === "comment" || undefined}>
        {attach && <label className="era-task-clip" aria-disabled={step.busy || undefined}>
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 11.5 12 19.5a5 5 0 0 1-7-7l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7L9.7 17.2a1.7 1.7 0 0 1-2.4-2.4L15 7" /></svg>
          <input type="file" aria-label="Приложить фото или файл" disabled={step.busy} onChange={e => {
            const chosen = e.target.files?.[0] ?? null;
            e.target.value = "";
            if (!chosen) return;
            setHeavy(chosen.size > MAX_FILE);
            setFile(chosen.size > MAX_FILE ? null : chosen);
          }} /></label>}
        {!write.wordless && <textarea ref={input} rows={1} value={text} maxLength={2000} aria-label={write.hint} placeholder={write.hint} onChange={e => setText(e.target.value)} />}
        <button type="submit" className="era-btn-primary" disabled={!ready || step.busy} aria-label={write.send}>{step.busy ? "…" : now === "comment" ? "↑" : write.send}</button>
      </div>
    </form>}
    {step.notice}

    {manage.length > 0 && <details><summary>Управлять заданием</summary>
      <div className="era-space-actions">{manage.map(a => <button type="button" key={a} disabled={step.busy} aria-expanded={a === "move" ? undefined : pick === a}
        onClick={() => a === "move" ? choose(a) : setPick(pick === a ? null : a)}>
        {{ move: "Изменить срок", assign: "Передать человеку", team_add: "Добавить в команду", team_remove: "Убрать из команды", cancel: "Отменить задание" }[a as "move"]}</button>)}</div>
      {(pick === "assign" || pick === "team_add") && <PersonPicker key={pick} label={pick === "assign" ? "Кому передать" : "Кого добавить"} busy={step.busy}
        onPick={id => void send(pick, { person_id: id })} />}
      {pick === "team_remove" && <div className="era-space-actions">{task.team.map(p =>
        <button type="button" key={p.id} disabled={step.busy} onClick={() => void send("team_remove", { person_id: p.id })}>Убрать: {p.name}</button>)}</div>}
      {pick === "cancel" && <div className="era-space-form"><p>Отменить задание? Исполнитель получит уведомление.</p>
        <button type="button" disabled={step.busy} onClick={() => void send("cancel")}>Да, отменить</button></div>}
    </details>}
    {onTask && task.for_me && plain && <button type="button" className="era-btn-primary" onClick={() => onTask(task.id)}>Открыть в «Заданиях»</button>}
  </div>;
}
