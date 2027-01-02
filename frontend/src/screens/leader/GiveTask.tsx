import { useEffect, useRef, useState } from "react";
import { spaceApi } from "../../api/client";
import { BottomSheet } from "../../components/BottomSheet";
import { useToast } from "../../components/Toast";
import { selectionHaptic, successHaptic } from "../../telegram/webApp";
import type { Space } from "../../types/leaderSpace";
import { PersonPicker, picker, useStep } from "./spaceShared";

const DAY = 86_400_000;
const EVENING = "T20:00";
/** Days from today, evening in Yerevan. Today is offered only while there is time left. */
const day = (days: number) => picker(new Date(Date.now() + days * DAY).toISOString()).slice(0, 10) + EVENING;
const DATES = [["Сегодня", 0], ["Завтра", 1], ["3 дня", 3], ["Неделя", 7]] as const;
const pretty = (value: string) => new Date(value + ":00Z").toLocaleString("ru-RU",
  { timeZone: "UTC", weekday: "short", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

const count1 = (people: number[], units: string[], member: unknown) => people.length === 1 && !units.length && !member;
const EMPTY = { title: "", text: "", deadline: "", custom: false, request: false, personal: false, daily: false, points: "", places: "", unit: "" };

/** Kept while the app is open, so a look at another section does not lose the text. */
let draft = EMPTY;

/** Words prepared by another screen. An unfinished draft is replaced: the person has just asked for this task. */
export type Preset = { title: string; text: string };
type Props = { space: Space; open: boolean; to: number[]; preset?: Preset; onClose: () => void; refresh: () => void };

/** The only form for giving work: who, what, by when. The server finds the department and the route. */
export function GiveTask({ space, open, to, preset, onClose, refresh }: Props) {
  const [form, setForm] = useState(draft);
  const [people, setPeople] = useState<number[]>([]);
  const [units, setUnits] = useState<string[]>([]);
  const [member, setMember] = useState<{ id: number; name: string } | null>(null);
  const step = useStep(refresh);
  const toast = useToast();
  const set = (change: Partial<typeof EMPTY>) => setForm(f => ({ ...f, ...change }));
  useEffect(() => { draft = form; }, [form]);
  // A closed sheet keeps the draft; only the recipient follows the window it was opened from.
  const last = useRef<number[] | null>(null);
  useEffect(() => {
    if (!open) { last.current = null; return; }
    if (last.current !== to && to.length) { setPeople(to); setUnits([]); setMember(null); }
    last.current = to;
  }, [open, to]);
  useEffect(() => { if (open && preset) setForm({ ...EMPTY, ...preset }); }, [open, preset]);

  const head = space.can.personal;
  const leaders = space.leaders.filter(p => p.can_give).sort((a, b) => Number(a.me) - Number(b.me));
  const others = leaders.filter(p => !p.me);
  const all = others.length > 0 && others.every(p => people.includes(p.id));
  // One person, several positions: the work must stay with the right one when a seat changes hands.
  const single = count1(people, units, member) ? leaders.find(p => p.id === people[0]) : undefined;
  const seatUnits = single && single.units.length > 1 ? space.units.filter(u => single.units.includes(u.key)) : [];
  const vacant = space.units.filter(u => !u.lead);
  const own = space.units.filter(u => u.mine);
  const count = people.length + units.length + (member ? 1 : 0);
  const needsUnit = !!member && (head || own.length > 1);
  const toggle = <T,>(list: T[], item: T) => { selectionHaptic(); return list.includes(item) ? list.filter(x => x !== item) : [...list, item]; };
  const personal = head && form.personal;
  const ready = count > 0 && form.title.trim().length >= 3 && (form.request || !!form.deadline) && (!needsUnit || !!form.unit) && !(personal && member);
  const missing = !count ? "Выберите, кому" : form.title.trim().length < 3 ? "Напишите, что сделать"
    : !form.request && !form.deadline ? "Выберите срок" : needsUnit && !form.unit ? "Выберите подразделение"
    : personal && member ? "Лично можно только руководителю" : "";

  const submit = async () => {
    const names = [...leaders.filter(p => people.includes(p.id)).map(p => p.name), ...(member ? [member.name] : []),
      ...vacant.filter(u => units.includes(u.key)).map(u => u.title)];
    const saved = await step.run(() => spaceApi.give({
      people: [...people, ...(member ? [member.id] : [])], units, unit: (member || seatUnits.length) && form.unit ? form.unit : null,
      title: form.title.trim(), text: form.text.trim(), deadline: form.deadline || null,
      kind: form.request ? "request" : "task", personal, daily: form.daily,
      points: head && !personal && !form.request ? Number(form.points) || 0 : 0,
      places: !personal && !form.request ? Number(form.places) || null : null,
    }));
    if (!saved) return;
    successHaptic();
    toast.show(`Отправлено: ${names.join(", ")}`, "success");
    setForm(EMPTY); setPeople([]); setUnits([]); setMember(null);
    onClose();
  };

  return <BottomSheet open={open} onClose={() => { if (!step.busy) onClose(); }} title="Новое задание">
    <form className="h1era era-give" onSubmit={e => { e.preventDefault(); if (ready) void submit(); }}>
      <fieldset>
        <legend>Кому</legend>
        <div className="era-give-chips">
          {others.length > 2 && <button type="button" aria-pressed={all}
            onClick={() => { selectionHaptic(); setPeople(all ? [] : others.map(p => p.id)); }}>Всем</button>}
          {leaders.map(p => <button type="button" key={p.id} aria-pressed={people.includes(p.id)} onClick={() => { setPeople(l => toggle(l, p.id)); set({ unit: "" }); }}>
            {p.me ? "Себе" : p.name}<small>{p.area}</small></button>)}
          {member && <button type="button" aria-pressed onClick={() => setMember(null)}>{member.name}<small>Участник, нажмите, чтобы убрать</small></button>}
        </div>
        {(head || own.length > 0) && <details><summary>Участнику или на свободную должность</summary>
          <PersonPicker label="Участник" busy={step.busy} onPick={(id, name) => space.leaders.some(p => p.id === id && p.can_give)
            ? setPeople(l => l.includes(id) ? l : [...l, id]) : setMember({ id, name })} />
          {vacant.length > 0 && <>
            <small>Задача на свободную должность дождётся назначения и придёт новому руководителю.</small>
            <div className="era-give-chips">{vacant.map(u => <button type="button" key={u.key} aria-pressed={units.includes(u.key)}
              onClick={() => setUnits(l => toggle(l, u.key))}>{u.title}</button>)}</div></>}
        </details>}
        {seatUnits.length > 0 && <label>По какой должности
          <select value={form.unit} onChange={e => set({ unit: e.target.value })}>
            <option value="">{single!.area}</option>
            {seatUnits.filter(u => u.title !== single!.area).map(u => <option key={u.key} value={u.key}>{u.title}</option>)}
          </select></label>}
        {needsUnit && <label>К какому подразделению относится
          <select value={form.unit} onChange={e => set({ unit: e.target.value })}>
            <option value="">Выберите</option>
            {(head ? space.units : own).map(u => <option key={u.key} value={u.key}>{u.title}</option>)}
          </select></label>}
      </fieldset>

      <label>Что сделать
        <input value={form.title} maxLength={255} placeholder="Например: подготовить афишу вечера" onChange={e => set({ title: e.target.value })} /></label>

      <fieldset>
        <legend>Срок</legend>
        <div className="era-give-chips" data-row>
          {DATES.filter(([, days]) => days || picker(new Date().toISOString()).slice(11) < "18:00").map(([label, days]) =>
            <button type="button" key={label} aria-pressed={!form.custom && form.deadline === day(days)}
              onClick={() => { selectionHaptic(); set({ deadline: day(days), custom: false }); }}>{label}</button>)}
          <button type="button" aria-pressed={form.custom} onClick={() => { selectionHaptic(); set({ custom: true, deadline: form.deadline || day(1) }); }}>Своя дата</button>
        </div>
        {form.custom && <input type="datetime-local" aria-label="Срок по Еревану" value={form.deadline} onChange={e => set({ deadline: e.target.value })} />}
        {form.deadline && <small aria-live="polite">До {pretty(form.deadline)}, по Еревану</small>}
      </fieldset>

      <label className="era-space-check"><input type="checkbox" checked={form.daily} onChange={e => set({ daily: e.target.checked })} />
        <span>Напоминать каждый день<small>{form.daily ? "Каждое утро, пока не сдадут результат" : "Иначе напомню за день, в день срока и каждый день после него"}</small></span></label>

      <details><summary>Подробности и условия</summary>
        <label>Подробности<textarea value={form.text} maxLength={2000} placeholder="Что важно учесть, ссылки" onChange={e => set({ text: e.target.value })} /></label>
        <label className="era-space-check"><input type="checkbox" checked={form.request} onChange={e => set({ request: e.target.checked, personal: false })} />
          <span>Это просьба<small>Можно отказаться, срок необязателен</small></span></label>
        {head && <label className="era-space-check"><input type="checkbox" checked={form.personal} onChange={e => set({ personal: e.target.checked, request: false })} />
          <span>Лично<small>Другие руководители не увидят</small></span></label>}
        {!form.request && !personal && <div className="h1era-grid">
          <label>Человек в команде<input type="number" min={1} max={50} placeholder="Без команды" value={form.places} onChange={e => set({ places: e.target.value })} /></label>
          {head && <label>Баллы каждому<input type="number" min={0} max={200} placeholder="0" value={form.points} onChange={e => set({ points: e.target.value })} /></label>}
        </div>}
      </details>

      {step.notice}
      <button type="submit" className="era-btn-primary" disabled={!ready || step.busy}>
        {step.busy ? "Отправляем…" : missing || (count > 1 ? `Отправить · ${count}` : "Отправить")}</button>
    </form>
  </BottomSheet>;
}
