import { type ReactNode, useEffect, useRef, useState } from "react";
import { spaceApi } from "../../api/client";
import { InitialsAvatar } from "../../components/InitialsAvatar";
import { SegmentedTabs } from "../../components/SegmentedTabs";
import { SkeletonList } from "../../components/Skeleton";
import { localDate, useGoals2027 } from "../../hooks/useGoals2027";
import type { Space, SpaceLeader, SpaceProject, SpaceTask } from "../../types/leaderSpace";
import { selectionHaptic } from "../../telegram/webApp";
import { pluralRu } from "../../utils/plural";
import { GiveTask } from "./GiveTask";
import { DECIDE, TaskRow, TaskSheet } from "./TaskSheet";
import { field, picker, useStep, when } from "./spaceShared";
import "../goals2027.css";
import "./leaderSpace.css";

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
    }, project?.id), "Проект сохранён. Задачи департаментам уйдут после запуска.");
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
    <h4>Что нужно от департаментов</h4>
    {space.units.filter(u => !["chair", "deputy"].includes(u.key)).map(u => <div key={u.key} className="era-space-part">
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
      <p>Департаменты получат свои задачи.{project.day ? " В Афише появится черновик события." : " Дата не указана, поэтому события в Афише не будет."}</p>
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

type Tab = "mine" | "people" | "feed" | "projects";
type Cards = (tasks: SpaceTask[]) => ReactNode;
const tasksText = (n: number) => `${n} ${pluralRu(n, "задача", "задачи", "задач")}`;

function Face({ leader, size }: { leader: SpaceLeader; size?: "sm" | "md" }) {
  const [first, last] = leader.name.split(" ");
  return <InitialsAvatar firstName={first} lastName={last} size={size ?? "md"} />;
}

function Load({ leader }: { leader: SpaceLeader }) {
  return <span className="era-desk-load">
    {leader.late > 0 && <i data-tone="late">{leader.late} просрочено</i>}
    {leader.review > 0 && <i data-tone="review">{leader.review} на проверке</i>}
    {!leader.late && !leader.review && <i>{leader.open ? tasksText(leader.open) : "Нет задач"}</i>}
  </span>;
}

/** Everyone on one screen: who holds which position and how their work is going. */
function People({ space, onOpen, onAppoint }: { space: Space; onOpen: (id: number) => void; onAppoint?: () => void }) {
  return <div className="era-desk-list">
    {space.leaders.map(p => <button type="button" key={p.id} className="era-desk-row" onClick={() => onOpen(p.id)}>
      <Face leader={p} />
      <span><b>{p.name}{p.me && " · вы"}</b><small>{p.area}</small></span>
      <Load leader={p} />
    </button>)}
    {space.vacant.length > 0 && <details className="era-desk-vacant">
      <summary>Свободные должности <b>{space.vacant.length}</b></summary>
      <ul>{space.vacant.map(v => <li key={v.title}>{v.title}</li>)}</ul>
      {onAppoint && <button type="button" onClick={onAppoint}>Назначить руководителя</button>}
    </details>}
  </div>;
}

/** The window of one leader: what they may do and everything they are working on. */
function Window({ leader, space, cards, onBack, onGive }: {
  leader: SpaceLeader; space: Space; cards: Cards; onBack: () => void; onGive: () => void;
}) {
  const head = useRef<HTMLHeadingElement>(null);
  useEffect(() => { head.current?.focus({ preventScroll: true }); head.current?.scrollIntoView({ block: "center" }); }, []);
  const theirs = space.tasks.filter(t => t.who_id === leader.id);
  const groups: [string, SpaceTask[]][] = [
    ["Просрочено", theirs.filter(t => t.open && t.late)],
    ["На проверке", theirs.filter(t => t.status === "Ждёт проверки")],
    ["В работе", theirs.filter(t => t.open && !t.late && t.status !== "Ждёт проверки")],
  ];
  const closed = theirs.filter(t => !t.open);
  return <div className="era-desk-window">
    <button type="button" className="era-desk-back" onClick={onBack}>← Все руководители</button>
    <div className="era-desk-person">
      <Face leader={leader} />
      <div><h3 ref={head} tabIndex={-1}>{leader.name}</h3><small>{leader.posts.join(", ")}</small></div>
    </div>
    {leader.can_give && !leader.me && <button type="button" className="era-btn-primary" onClick={onGive}>Дать задание</button>}
    {!leader.can_give && <small>Задачи этому заместителю даёт его руководитель.</small>}
    {groups.map(([title, tasks]) => tasks.length > 0 && <section key={title} className="era-desk-group"><h4>{title} · {tasks.length}</h4>{cards(tasks)}</section>)}
    {!groups.some(([, tasks]) => tasks.length) && <p>Открытых задач нет.</p>}
    {closed.length > 0 && <details><summary>Закрыто за две недели <b>{closed.length}</b></summary>{cards(closed)}</details>}
    <details><summary>Что доступно по должности</summary><ul>{leader.rights.map(r => <li key={r}>{r}</li>)}</ul></details>
  </div>;
}

function Mine({ space, waiting, cards }: { space: Space; waiting: SpaceTask[]; cards: Cards }) {
  const rest = space.tasks.filter(t => t.open && !waiting.includes(t));
  const mine = rest.filter(t => t.for_me);
  const others = rest.filter(t => !t.for_me);
  const sent = others.filter(t => t.from_me);
  return <>
    <section className="era-desk-group"><h4>Делаю я · {mine.length}</h4>
      {mine.length ? cards(mine) : <p>Новых задач для вас нет.</p>}</section>
    {space.units.filter(u => u.mine).map(u => {
      const area = others.filter(t => t.unit === u.key && !t.from_me);
      return area.length > 0 && <details key={u.key}><summary>{u.title} <b>{area.length}</b></summary>{cards(area)}</details>;
    })}
    {sent.length > 0 && <details><summary>Поручено мной <b>{sent.length}</b></summary>{cards(sent)}</details>}
  </>;
}

const yerevanDay = (shift = 0) => picker(new Date(Date.now() + shift * 86_400_000).toISOString()).slice(0, 10);
const LENSES = {
  all: { label: "Все", test: () => true },
  late: { label: "Просрочено", test: (t: SpaceTask) => t.late },
  review: { label: "Ждут проверки", test: (t: SpaceTask) => t.status === "Ждёт проверки" },
  free: { label: "Без исполнителя", test: (t: SpaceTask) => !t.who_id },
} as const;
type Lens = keyof typeof LENSES;

/** Everything the leaders are doing, in the order in which it is due. */
function Feed({ space, cards }: { space: Space; cards: Cards }) {
  const [unit, setUnit] = useState("");
  const [lens, setLens] = useState<Lens>("all");
  const feed = space.tasks.filter(t => !t.position && (!unit || t.unit === unit));
  const open = feed.filter(t => t.open), closed = feed.filter(t => !t.open);
  const today = yerevanDay(), week = yerevanDay(7);
  const group = (t: SpaceTask) => {
    const day = t.due && picker(t.due).slice(0, 10);
    return t.late ? "Просрочено" : t.status === "Ждёт проверки" ? "Ждут проверки" : !day ? "Без срока"
      : day <= today ? "Сегодня" : day <= week ? "Ближайшие 7 дней" : "Позже";
  };
  const shown = open.filter(LENSES[lens].test).sort((a, b) => (a.due ?? "9").localeCompare(b.due ?? "9"));
  const units = space.units.filter(u => space.tasks.some(t => t.unit === u.key && !t.position));
  return <>
    <div className="era-feed-chips" role="group" aria-label="Что показать">
      {(Object.keys(LENSES) as Lens[]).map(key => {
        const count = open.filter(LENSES[key].test).length;
        return (key === "all" || key === lens || count > 0) && <button type="button" key={key} aria-pressed={lens === key}
          onClick={() => { selectionHaptic(); setLens(key); }}>{LENSES[key].label} <b>{count}</b></button>;
      })}
    </div>
    {units.length > 1 && <select aria-label="Подразделение" value={unit} onChange={e => setUnit(e.target.value)}>
      <option value="">Все подразделения</option>
      {units.map(u => <option key={u.key} value={u.key}>{u.title}</option>)}
    </select>}
    {["Просрочено", "Сегодня", "Ждут проверки", "Ближайшие 7 дней", "Позже", "Без срока"].map(title => {
      const tasks = shown.filter(t => group(t) === title);
      return tasks.length > 0 && <section key={title} className="era-desk-group" data-tone={title === "Просрочено" ? "late" : undefined}>
        <h4>{title} · {tasks.length}</h4>{cards(tasks)}</section>;
    })}
    {!shown.length && <p>{lens === "all" && !unit ? "Открытых заданий нет." : "Здесь пусто. Выберите другой фильтр."}</p>}
    {closed.length > 0 && <details><summary>Недавно закрытые и открытые для участников <b>{closed.length}</b></summary>{cards(closed)}</details>}
  </>;
}

type Props = {
  onTask?: (id: number) => void;
  /** A task from a bot message, or "new" to start with the form. */
  start?: number | "new" | null;
  /** The link is used once: coming back to this screen must not open the form again. */
  onStarted?: () => void;
  onAppoint?: () => void;
  /** Shown to people without a 2027 appointment. */
  fallback?: ReactNode;
};

/** One working space for every leader. The position decides what is inside. */
export function LeaderSpace({ onTask, start = null, onStarted, onAppoint, fallback = null }: Props) {
  const { data, refresh, failed, denied } = useGoals2027(spaceApi.board);
  const [chosen, setTab] = useState<Tab | null>(null);
  const [person, setPerson] = useState<number | null>(null);
  const [giving, setGiving] = useState<{ open: boolean; to: number[] }>({ open: start === "new", to: [] });
  const [focus, setFocus] = useState(typeof start === "number" ? start : null);
  useEffect(() => { if (start) onStarted?.(); }, [start, onStarted]);
  // The link was sent to somebody whose appointment has ended: the task itself is still theirs.
  useEffect(() => { if (denied && focus) onTask?.(focus); }, [denied, focus, onTask]);
  if (denied) return <>{fallback}</>;
  if (!data) return failed ? <button type="button" onClick={refresh}>Повторить загрузку задач</button>
    : <div role="status" aria-label="Загружаем пространство"><SkeletonList count={3} /></div>;

  const me = data.leaders.find(p => p.me);
  const title = (key: string | null) => data.units.find(u => u.key === key)?.title;
  const cards: Cards = tasks => tasks.length > 0 && <div className="era-desk-list">
    {tasks.map(t => <TaskRow key={t.id} task={t} unit={title(t.unit)} onOpen={() => { selectionHaptic(); setFocus(t.id); }} />)}</div>;
  const waiting = data.tasks.filter(t => t.actions.some(a => DECIDE.includes(a)));
  const opened = data.leaders.find(p => p.id === person);
  const linked = focus ? data.tasks.find(t => t.id === focus) : undefined;
  const tab = chosen ?? (data.can.personal ? "people" : "mine");
  const give = (to: number[] = []) => setGiving({ open: true, to });

  return <section aria-label="Пространство руководителей" className="h1era era-desk">
    {opened ? <Window leader={opened} space={data} cards={cards} onBack={() => setPerson(null)} onGive={() => give([opened.id])} /> : <>
      <header className="era-desk-hero">
        {me && <div className="era-desk-person"><Face leader={me} />
          <div><h2>{me.name}</h2><small>{me.posts.join(", ")}</small></div></div>}
        <button type="button" className="era-btn-primary" onClick={() => give()}>＋ Дать задание</button>
      </header>

      {focus && !linked && <p role="status">Это задание уже закрыто или вам больше не доступно.</p>}

        {waiting.length > 0 && <section className="era-desk-group" data-tone="decide">
          <h4>Ждут вашего решения · {waiting.length}</h4>{cards(waiting)}</section>}
        <SegmentedTabs<Tab> active={tab} onChange={setTab} options={[
          ...(data.can.personal ? [{ value: "people" as const, label: "Люди" }, { value: "mine" as const, label: "Моё" }]
            : [{ value: "mine" as const, label: "Моё" }, { value: "people" as const, label: "Люди" }]),
          { value: "feed", label: "Лента" }, { value: "projects", label: "Проекты" }]} />
        <div key={tab} className="era-desk-tab">
          {tab === "people" && <People space={data} onOpen={setPerson} onAppoint={onAppoint} />}
          {tab === "mine" && <>
            <Mine space={data} waiting={waiting} cards={cards} />
            {me && <details><summary>Что мне доступно</summary><ul>{me.rights.map(r => <li key={r}>{r}</li>)}</ul></details>}
          </>}
          {tab === "feed" && <Feed space={data} cards={cards} />}
          {tab === "projects" && <>
            {data.projects.length ? data.projects.map(p => <ProjectCard key={p.id} project={p} space={data} refresh={refresh} cards={cards} />)
              : <p>Проектов пока нет.</p>}
            {data.can.project ? <details><summary>Новый проект</summary><ProjectForm space={data} refresh={refresh} /></details>
              : <small>Новый проект вносит руководитель проектной деятельности.</small>}
          </>}
        </div>
    </>}
    <TaskSheet task={linked} unit={linked && title(linked.unit)} refresh={refresh} onClose={() => setFocus(null)} onTask={onTask} />
    <GiveTask space={data} open={giving.open} to={giving.to} onClose={() => setGiving(g => ({ ...g, open: false }))} refresh={refresh} />
  </section>;
}
