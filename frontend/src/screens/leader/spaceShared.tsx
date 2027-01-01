import { useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { localDate, localTime } from "../../hooks/useGoals2027";
import { recruitment } from "../recruitment/api";

export const field = (form: FormData, name: string) => String(form.get(name) ?? "").trim();
export const when = (iso: string) => `${localDate(iso)}, ${localTime(iso)}`;
/** Value of a date field in Yerevan time, whatever the phone is set to. */
export const picker = (iso: string) => new Date(iso).toLocaleString("sv-SE", { timeZone: "Asia/Yerevan" }).slice(0, 16).replace(" ", "T");

export function useStep(refresh: () => void) {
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

export function PersonPicker({ label, busy, onPick }: { label: string; busy: boolean; onPick: (id: number, name: string) => void }) {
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
