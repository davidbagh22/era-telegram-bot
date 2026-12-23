import { type FormEvent, type ReactNode, useRef, useState } from "react";
import { ApiError, spaceApi } from "../../api/client";
import { Card } from "../../components/Card";
import { SegmentedTabs } from "../../components/SegmentedTabs";
import { localDate, localTime, useGoals2027 } from "../../hooks/useGoals2027";
import type { Space, SpaceAction, SpaceProject, SpaceTask, SpaceUnit } from "../../types/leaderSpace";
import { recruitment } from "../recruitment/api";
import "../goals2027.css";
import "./leaderSpace.css";

const field = (form: FormData, name: string) => String(form.get(name) ?? "").trim();
const when = (iso: string) => `${localDate(iso)}, ${localTime(iso)}`;
/** Value of a date field in Yerevan time, whatever the phone is set to. */
const picker = (iso: string) => new Date(iso).toLocaleString("sv-SE", { timeZone: "Asia/Yerevan" }).slice(0, 16).replace(" ", "T");

function useStep(refresh: () => void) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const lock = useRef(false);
  const run = async (work: () => Promise<unknown>, done = "") => {
    if (lock.current) return false;
    lock.current = true;
    setBusy(true);
    setNotice("");
    try {
      await work();
      setNotice(done);
      refresh();
      return true;
    } catch (err) {
      // The server explains a refusal in plain words; everything else is a connection problem.
      setNotice(err instanceof ApiError && [403, 409, 422].includes(err.status) ? err.message : "Не получилось сохранить. Проверьте связь и попробуйте ещё раз.");
      return false;
    } finally {
      lock.current = false;
      setBusy(false);
    }
  };
  return { busy, run, notice: notice && <p role="status">{notice}</p> };
}

function PersonPicker({ label, busy, onPick }: { label: string; busy: boolean; onPick: (id: number, name: string) => void }) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<{ id: number; name: string }[] | null>(null);
  const [failed, setFailed] = useState(false);
  return <div className="era-space-form">
    <label>{label}<input value={q} maxLength={60} placeholder="Имя или фамилия" onChange={e => setQ(e.target.value)} /></label>
    <button type="button" disabled={busy || q.trim().length < 2} onClick={async () => {
      setFailed(false);
      try { setFound(await recruitment.people(q)); } catch { setFailed(true); }
    }}>Найти</button>
    {failed && <p role="status">Поиск не ответил. Попробуйте ещё раз.</p>}
    {found?.length === 0 && <p role="status">Никого не нашли. Проверьте имя.</p>}
    {found?.map(p => <button type="button" key={p.id} disabled={busy} onClick={() => { onPick(p.id, p.name); setFound(null); setQ(""); }}>{p.name}</button>)}
  </div>;
}

const ACTIONS: Record<SpaceAction, { label: string; text?: string; optional?: boolean; date?: boolean; confirm?: string }> = {
  accept: { label: "Взять в работу" },
  decline: { label: "Не могу взять", text: "Почему не получится" },
  done: { label: "Готово", text: "Что сделано, ссылка на результат" },
  approve: { label: "Принять результат" },
  return: { label: "Вернуть", text: "Что доработать" },
  move_yes: { label: "Согласиться на новый срок" },
  move_no: { label: "Оставить прежний срок", text: "Комментарий", optional: true },
  ask_move: { label: "Попросить перенести срок", text: "Почему нужен перенос", date: true },
  move: { label: "Изменить срок", date: true },
  assign: { label: "Передать человеку" },
  team_add: { label: "Добавить в команду" },
  team_remove: { label: "Убрать из команды" },
  cancel: { label: "Отменить", confirm: "Отменить задачу? Исполнитель получит уведомление." },
};
const DIRECT: SpaceAction[] = ["accept", "approve", "move_yes"];

function TaskCard({ task, unit, refresh, onTask }: { task: SpaceTask; unit?: string; refresh: () => void; onTask?: (id: number) => void }) {
  const [open, setOpen] = useState<SpaceAction | null>(null);
  const step = useStep(refresh);
  const send = async (action: SpaceAction, body: object = {}) => {
    if (await step.run(() => spaceApi.act(task.id, { action, ...body }))) setOpen(null);
  };
  const form = open && ACTIONS[open];
  return <details className="era-space-task">
    <summary>
      <span className="era-space-line"><b>{task.title}</b><i data-late={task.late || undefined}>{task.move ? "Просят перенос" : task.status}</i></span>
      <small>{[task.kind === "request" && "Запрос", task.personal && "Личная", unit, task.who ?? "Ждёт назначения",
        task.due && `до ${when(task.due)}`, task.places && `команда ${task.team.length} из ${task.places}`,
        task.points > 0 && `${task.points} баллов каждому`].filter(Boolean).join(" · ")}</small>
    </summary>
    {task.text !== task.title && <p className="era-space-text">{task.text}</p>}
    {task.author && <small>От: {task.author}</small>}
    {task.team.length > 0 && <p>Команда: {task.team.map(p => p.name).join(", ")}</p>}
    {task.answer && <p className="era-space-text">Ответ: {task.answer}</p>}
    {task.move && <p>Просят перенести на {when(task.move.to)}. {task.move.why}</p>}
    <div className="era-space-actions">
      {task.actions.map(a => <button type="button" key={a} disabled={step.busy} aria-expanded={DIRECT.includes(a) ? undefined : open === a}
        onClick={() => DIRECT.includes(a) ? void send(a) : setOpen(open === a ? null : a)}>{ACTIONS[a].label}</button>)}
      {onTask && task.for_me && <button type="button" onClick={() => onTask(task.id)}>Открыть в «Заданиях»</button>}
    </div>
    {open === "assign" || open === "team_add"
      ? <PersonPicker key={open} label={open === "assign" ? "Кому передать" : "Кого добавить"} busy={step.busy} onPick={id => void send(open, { person_id: id })} />
      : open === "team_remove" ? <div className="era-space-actions">{task.team.map(p =>
        <button type="button" key={p.id} disabled={step.busy} onClick={() => void send("team_remove", { person_id: p.id })}>Убрать: {p.name}</button>)}</div>
      : form && <form key={open} onSubmit={e => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        void send(open!, { text: field(data, "text"), ...(form.date ? { deadline: field(data, "deadline") } : {}) });
      }}>
        {form.confirm && <p>{form.confirm}</p>}
        {form.date && <label>Новый срок по Еревану<input name="deadline" type="datetime-local" required defaultValue={task.due ? picker(task.due) : ""} /></label>}
        {form.text && <label>{form.text}<textarea name="text" required={!form.optional} maxLength={2000} /></label>}
        <button type="submit" disabled={step.busy}>{form.confirm ? "Да, отменить" : "Отправить"}</button>
      </form>}
    {step.notice}
  </details>;
}

function NewTask({ space, refresh }: { space: Space; refresh: () => void }) {
  const [unit, setUnit] = useState("");
  const [kind, setKind] = useState("task");
  const [to, setTo] = useState("lead");
  const [person, setPerson] = useState<{ id: number; name: string } | null>(null);
  const step = useStep(refresh);
  const item = space.units.find(u => u.key === unit);
  const own = !!item && (item.mine || space.can.personal);
  const seats = space.can.personal && kind === "task" ? item?.seats ?? [] : [];
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    const saved = await step.run(() => spaceApi.create({
      unit, kind, title: field(data, "title"), text: field(data, "text"), deadline: field(data, "deadline") || null,
      points: Number(field(data, "points")) || 0, places: Number(field(data, "places")) || null,
      ...(to === "person" ? { person_id: person?.id } : {}), ...(to.startsWith("seat:") ? { seat: to.slice(5) } : {}),
    }), item?.lead || to === "person" ? "Отправлено. Уведомление придёт в личный чат." : "Сохранено. Задача дождётся назначения и придёт новому руководителю.");
    if (saved) { form.reset(); setPerson(null); setTo("lead"); }
  };
  const reset = () => { setTo("lead"); setPerson(null); };
  return <details>
    <summary>Новая задача или запрос</summary>
    <form onSubmit={submit}>
      <label>Что отправить
        <select value={kind} onChange={e => { setKind(e.target.value); reset(); }}>
          <option value="task">Задача со сроком</option>
          <option value="request">Запрос: можно согласиться или отказать</option>
        </select>
      </label>
      <label>Направление
        <select required value={unit} onChange={e => { setUnit(e.target.value); reset(); }}>
          <option value="">Выберите направление</option>
          {space.units.map(u => <option key={u.key} value={u.key}>{u.title}{u.lead ? ` · ${u.lead}` : " · ждёт назначения"}</option>)}
        </select>
      </label>
      {own && <label>Кому
        <select value={to} onChange={e => { setTo(e.target.value); setPerson(null); }}>
          <option value="lead">Направлению, видят все руководители</option>
          <option value="person">Конкретному человеку, видят все руководители</option>
          {seats.map((s, i) => <option key={s} value={`seat:${s}`}>{i ? "Заместителю" : "Руководителю"} лично, другие не видят</option>)}
        </select>
      </label>}
      {to === "person" && (person ? <p>Исполнитель: {person.name}</p>
        : <PersonPicker label="Исполнитель" busy={step.busy} onPick={(id, name) => setPerson({ id, name })} />)}
      <label>{kind === "task" ? "Задача" : "Запрос"}<input name="title" required minLength={3} maxLength={255} /></label>
      <label>Подробности<textarea name="text" maxLength={2000} /></label>
      <label>Срок по Еревану{kind === "request" ? ", если есть" : ""}<input name="deadline" type="datetime-local" required={kind === "task"} /></label>
      {kind === "task" && !to.startsWith("seat:") && <div className="h1era-grid">
        <label>Человек в команде<input name="places" type="number" min={1} max={50} placeholder="Без команды" /></label>
        {space.can.personal && <label>Баллы каждому<input name="points" type="number" min={0} max={200} placeholder="0" /></label>}
      </div>}
      <button type="submit" disabled={step.busy || (to === "person" && !person)}>Отправить</button>
      {step.notice}
    </form>
  </details>;
}

function ProjectForm({ space, project, refresh, onDone }: { space: Space; project?: SpaceProject; refresh: () => void; onDone?: () => void }) {
  const [parts, setParts] = useState<string[]>(project?.parts.map(p => p.unit) ?? []);
  const step = useStep(refresh);
  const saved = (unit: string) => project?.parts.find(p => p.unit === unit);
  return <form onSubmit={async e => {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    const ok = await step.run(() => spaceApi.save({
      title: field(data, "title"), description: field(data, "description"), day: field(data, "day") || null,
      at: field(data, "at") || null, place: field(data, "place"), costs: field(data, "costs"),
      parts: parts.map(unit => ({ unit, what: field(data, `what:${unit}`), deadline: field(data, `deadline:${unit}`) })),
    }, project?.id), "Проект сохранён. Задачи направлениям уйдут после запуска.");
    if (!ok) return;
    if (onDone) onDone(); else { form.reset(); setParts([]); }
  }}>
    <label>Название<input name="title" required minLength={3} maxLength={200} defaultValue={project?.title} /></label>
    <label>Идея и результат<textarea name="description" required minLength={3} maxLength={4000} defaultValue={project?.text} /></label>
    <div className="h1era-grid">
      <label>Дата<input name="day" type="date" defaultValue={project?.day ?? ""} /></label>
      <label>Время<input name="at" type="time" defaultValue={project?.time ?? ""} /></label>
    </div>
    <label>Место<input name="place" maxLength={255} defaultValue={project?.place ?? ""} /></label>
    <label>Расходы, если есть<input name="costs" maxLength={500} placeholder="Сумма и на что" defaultValue={project?.costs ?? ""} /></label>
    <small>Проект с расходами запускает только Давид.</small>
    <h4>Что нужно от направлений</h4>
    {space.units.map(u => <div key={u.key} className="era-space-part">
      <label className="era-space-check"><input type="checkbox" checked={parts.includes(u.key)}
        onChange={e => setParts(e.target.checked ? [...parts, u.key] : parts.filter(p => p !== u.key))} />
        <span>{u.title}<small>{u.lead ?? "Ждёт назначения"}</small></span></label>
      {parts.includes(u.key) && <>
        <label>Что сделать<textarea name={`what:${u.key}`} required minLength={3} maxLength={2000} defaultValue={saved(u.key)?.what} /></label>
        <label>Срок по Еревану<input name={`deadline:${u.key}`} type="datetime-local" required
          defaultValue={saved(u.key) ? picker(saved(u.key)!.deadline) : ""} /></label>
      </>}
    </div>)}
    <button type="submit" disabled={step.busy || !parts.length}>Сохранить проект</button>
    {step.notice}
  </form>;
}

function ProjectCard({ project, space, refresh, cards }: { project: SpaceProject; space: Space; refresh: () => void; cards: (tasks: SpaceTask[]) => ReactNode }) {
  const [mode, setMode] = useState<"edit" | "close" | "launch" | null>(null);
  const step = useStep(refresh);
  const title = (key: string) => space.units.find(u => u.key === key)?.title ?? key;
  const tasks = space.tasks.filter(t => t.project === project.id);
  const ready = tasks.filter(t => t.status === "Готово").length;
  return <details className="era-space-task">
    <summary>
      <span className="era-space-line"><b>{project.title}</b><i>{project.launched ? "Идёт" : "Ждёт запуска"}</i></span>
      <small>{[project.day && localDate(project.day), project.time, project.place, project.costs && `расходы: ${project.costs}`,
        project.launched ? `готово частей: ${ready} из ${tasks.length}` : `частей: ${project.parts.length}`].filter(Boolean).join(" · ")}</small>
    </summary>
    <p className="era-space-text">{project.text}</p>
    {project.launched ? cards(tasks) : project.parts.map(p => <div key={p.unit} className="h1era-goal">
      <b>{title(p.unit)}</b><p>{p.what}</p><small>до {when(p.deadline)}</small></div>)}
    {!project.launched && <div className="era-space-actions">
      {project.can_launch && <button type="button" disabled={step.busy} onClick={() => setMode("launch")}>Запустить</button>}
      {project.can_edit && <button type="button" onClick={() => setMode(mode === "edit" ? null : "edit")}>Изменить</button>}
      {project.can_close && <button type="button" onClick={() => setMode("close")}>Не запускать</button>}
    </div>}
    {!project.launched && !project.can_launch && <small>{project.costs ? "Запускает Давид: в проекте есть расходы." : "Запускают Давид или Елена."}</small>}
    {!project.launched && mode === "launch" && <div className="era-space-form">
      <p>Направления получат свои задачи.{project.day ? " В Афише появится черновик события." : " Дата не указана, поэтому события в Афише не будет."}</p>
      <button type="button" disabled={step.busy} onClick={() => void step.run(() => spaceApi.launch(project.id))}>Подтвердить запуск</button>
    </div>}
    {!project.launched && mode === "edit" && <ProjectForm space={space} project={project} refresh={refresh} onDone={() => setMode(null)} />}
    {!project.launched && mode === "close" && <form onSubmit={e => {
      e.preventDefault();
      const text = field(new FormData(e.currentTarget), "text");
      void step.run(() => spaceApi.close(project.id, text));
    }}>
      <label>Почему не запускаем<textarea name="text" maxLength={2000} required /></label>
      <button type="submit" disabled={step.busy}>Закрыть проект</button>
    </form>}
    {step.notice}
  </details>;
}

function UnitLead({ unit, appoint, refresh }: { unit: SpaceUnit; appoint: boolean; refresh: () => void }) {
  const [person, setPerson] = useState<{ id: number; name: string } | null>(null);
  const [ask, setAsk] = useState(false);
  const step = useStep(refresh);
  const filled = unit.lead && !unit.temporary;
  return <div className="h1era-goal">
    <div className="h1era-pair"><b>{unit.title}</b><span>{unit.lead ? unit.lead + (unit.temporary ? " · временно" : "") : "Ждёт назначения"}</span></div>
    {appoint && unit.seat && <div className="era-space-form">
      {!ask ? <button type="button" onClick={() => setAsk(true)}>{filled ? "Завершить полномочия" : "Назначить лидера"}</button>
        : filled ? <>
          <p>{unit.lead} больше не будет вести направление. Открытые задачи направления перейдут временному руководителю.</p>
          <button type="button" disabled={step.busy} onClick={async () => { if (await step.run(() => spaceApi.end(unit.seat!))) setAsk(false); }}>Подтвердить завершение</button>
        </> : person ? <>
          <p>{person.name} · {unit.title}. Срок один год с сегодняшнего дня. Человек получит роль лидера, задачи направления и личное сообщение.</p>
          <button type="button" disabled={step.busy} onClick={async () => {
            if (await step.run(() => spaceApi.appoint(unit.seat!, person.id))) { setAsk(false); setPerson(null); }
          }}>Подтвердить назначение</button>
        </> : <PersonPicker label="Кого назначить" busy={step.busy} onPick={(id, name) => setPerson({ id, name })} />}
      {ask && <button type="button" onClick={() => { setAsk(false); setPerson(null); }}>Назад</button>}
      {step.notice}
    </div>}
  </div>;
}

type Tab = "mine" | "feed" | "projects";
const NEEDS_ANSWER: SpaceAction[] = ["accept", "done", "approve", "move_yes"];

/** The leader's own area, the feed shared by all leaders and projects split by direction. */
export function LeaderSpace({ onTask }: { onTask?: (id: number) => void }) {
  const { data, refresh, failed, denied } = useGoals2027(spaceApi.board);
  const [tab, setTab] = useState<Tab>("mine");
  const [filter, setFilter] = useState("");
  if (denied) return null;
  if (!data) return failed ? <button type="button" onClick={refresh}>Повторить загрузку задач направлений</button> : null;
  const title = (key: string | null) => data.units.find(u => u.key === key)?.title;
  const cards = (tasks: SpaceTask[]) => tasks.map(t => <TaskCard key={t.id} task={t} unit={title(t.unit)} refresh={refresh} onTask={onTask} />);
  const waiting = data.tasks.filter(t => t.actions.some(a => NEEDS_ANSWER.includes(a)));
  const rest = data.tasks.filter(t => !waiting.includes(t));
  const sent = rest.filter(t => t.open && t.from_me && !t.for_me);
  const feed = data.tasks.filter(t => !filter || t.unit === filter);
  return <section aria-label="Пространство руководителей" className="h1era-stack">
    <Card className="h1era era-space">
      <h3>Пространство руководителей</h3>
      <SegmentedTabs<Tab> active={tab} onChange={setTab} options={[
        { value: "mine", label: "Моё" }, { value: "feed", label: "Общая лента" }, { value: "projects", label: "Проекты" }]} />
      {tab === "mine" && <>
        <h4>Ждут вас · {waiting.length}</h4>
        {waiting.length ? cards(waiting) : <p>Всё сделано, новых задач нет.</p>}
        <NewTask space={data} refresh={refresh} />
        {data.units.filter(u => u.mine).map(u => {
          const area = rest.filter(t => t.open && t.unit === u.key);
          if (u.temporary && !area.length) return null;
          return <details key={u.key}><summary>{u.title}{u.temporary && " · временно"} <b>{area.length}</b></summary>
            {area.length ? cards(area) : <p>Других открытых задач нет.</p>}
          </details>;
        })}
        {sent.length > 0 && <details><summary>Поручено мной <b>{sent.length}</b></summary>{cards(sent)}</details>}
      </>}
      {tab === "feed" && <>
        <label>Направление
          <select value={filter} onChange={e => setFilter(e.target.value)}>
            <option value="">Все направления</option>
            {data.units.map(u => <option key={u.key} value={u.key}>{u.title}</option>)}
          </select>
        </label>
        {feed.some(t => t.open) ? cards(feed.filter(t => t.open)) : <p>Открытых задач нет.</p>}
        {feed.some(t => !t.open) && <details><summary>Недавно закрытые и открытые для участников <b>{feed.filter(t => !t.open).length}</b></summary>{cards(feed.filter(t => !t.open))}</details>}
        <details><summary>Кто ведёт направления</summary>
          {data.units.map(u => <UnitLead key={u.key} unit={u} appoint={data.can.appoint} refresh={refresh} />)}
        </details>
      </>}
      {tab === "projects" && <>
        {data.projects.length ? data.projects.map(p => <ProjectCard key={p.id} project={p} space={data} refresh={refresh} cards={cards} />)
          : <p>Проектов пока нет.</p>}
        {data.can.project ? <details><summary>Новый проект</summary><ProjectForm space={data} refresh={refresh} /></details>
          : <small>Новый проект вносит руководитель проектной деятельности.</small>}
      </>}
    </Card>
  </section>;
}
