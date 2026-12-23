import { useEffect, useState } from "react";
import { ApiError, goalsApi } from "../../api/client";
import type { Board } from "../../types/goals2027";

function MemberReview({ id, board }: { id: number; board: Board }) {
  const [values, setValues] = useState<Record<string, string> | null>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [hints, setHints] = useState<Record<string, number | null>>({});
  useEffect(() => {
    let alive = true;
    goalsApi.assessment(id).then(({ assessment, hints }) => {
      if (!alive) return;
      setHints(hints ?? {});
      setValues(Object.fromEntries(Object.entries(assessment?.ratings ?? {}).map(([k, v]) => [k, String(v)])));
      setNotice(assessment ? assessment.score + "% · " + assessment.status : "Оценки пока нет");
    }).catch(() => { if (alive) setNotice("Не удалось получить оценку. Обновите страницу."); });
    return () => { alive = false; };
  }, [id]);
  if (!values) return <p>{notice || "Загрузка…"}</p>;
  return <form onSubmit={async event => {
    event.preventDefault();
    setBusy(true);
    try {
      const result = await goalsApi.rate(id, Object.fromEntries(board.weights.map(w => [w.key, Number(values[w.key])])));
      setNotice("Сохранено · " + result.score + "% · " + result.status);
    } catch { setNotice("Не удалось сохранить. Проверьте доступ и баллы."); }
    finally { setBusy(false); }
  }}>
    <p role="status">{notice}</p>
    {Object.values(hints).some(v => v !== null) && <p>
      <small>Расчёт по задачам и отчётам: {board.weights.filter(w => hints[w.key] != null).map(w => `${w.label.toLowerCase()} — ${hints[w.key]}`).join(", ")}.</small>{" "}
      <button type="button" disabled={busy} onClick={() => setValues({ ...values,
        ...Object.fromEntries(Object.entries(hints).filter(([, v]) => v !== null).map(([k, v]) => [k, String(v)])) })}>Подставить расчёт</button>
    </p>}
    {board.weights.map(w => <label className="h1era-pair" key={w.key}>
      <span>{w.label} · {w.weight}%{hints[w.key] != null ? ` · расчёт ${hints[w.key]}` : ""}</span>
      <input type="number" inputMode="numeric" min="0" max="100" step="1" required disabled={busy}
        value={values[w.key] ?? ""} onChange={e => setValues({ ...values, [w.key]: e.target.value })} />
    </label>)}
    <button type="submit" disabled={busy}>Сохранить оценку</button>
  </form>;
}

export function ReviewEditor({ board }: { board: Board }) {
  const [id, setId] = useState(0);
  return <details onToggle={e => { if (!e.currentTarget.open) setId(0); }}>
    <summary>Оценить руководителя</summary>
    <label>Руководитель
      <select value={id} onChange={e => setId(Number(e.target.value))}>
        <option value={0}>Выберите человека</option>
        {board.reviewees.map(r => <option key={r.id} value={r.id}>{r.name} · {board.positions.filter(p => r.roles.includes(p.key)).map(p => p.title.split(" — ")[0]).join(", ")}</option>)}
      </select>
    </label>
    {id !== 0 && board.reviewees.some(p => p.id === id) && <MemberReview key={id} id={id} board={board} />}
  </details>;
}

export function OutcomeEditor({ refresh }: { refresh: () => void }) {
  const [kind, setKind] = useState("projects");
  const [remove, setRemove] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  return <details>
    <summary>Подтверждение результатов</summary>
    <form onChange={() => setMessage("")} onSubmit={async e => {
      e.preventDefault();
      const form = new FormData(e.currentTarget);
      const payload = { occurred_on: String(form.get("when")), ...(kind === "reach" ? { reach: Number(form.get("reach")) } : {}) };
      setBusy(true);
      try {
        const result = await goalsApi.outcome(kind, Number(form.get("source")), remove ? undefined : payload);
        setMessage(!result.changed ? "Данные уже актуальны." : remove ? "Подтверждение отменено." : "Результат подтверждён.");
        refresh();
      } catch (err) {
        setMessage(err instanceof ApiError && err.status === 409 ? "Сначала отмените прошлое подтверждение." :
          "Проверьте номер, статус записи и дату. Будущие результаты подтвердить нельзя.");
      } finally { setBusy(false); }
    }}>
      <label>Показатель
        <select value={kind} onChange={e => setKind(e.target.value)}>
          <option value="projects">Завершённый проект</option>
          <option value="initiatives">Участие во внешней инициативе</option>
          <option value="partners">Новый действующий партнёр</option>
          <option value="international">Международная возможность</option>
          <option value="reach">Охват публикации</option>
        </select>
      </label>
      <label>Номер записи в ЭРА<input name="source" type="number" required min={1} /></label>
      <label><input type="checkbox" checked={remove} onChange={e => setRemove(e.target.checked)} /> Отменить подтверждение</label>
      {!remove && <label>Дата результата<input type="date" name="when" required min="2027-01-01" max="2027-06-30" /></label>}
      {!remove && kind === "reach" && <label>Охват<input type="number" required min={0} name="reach" /></label>}
      <button type="submit" disabled={busy}>{remove ? "Отменить подтверждение" : "Подтвердить результат"}</button>
      <p role="status">{message}</p>
    </form>
  </details>;
}

export function AppointmentEditor({ board, refresh }: { board: Board; refresh: () => void }) {
  const [key, setKey] = useState("");
  const [choice, setChoice] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const current = board.links?.[key] ?? null;
  const label = (id: number) => board.appointments?.find(a => a.id === id)?.label ?? "Назначение завершено";
  return <details>
    <summary>Доступ к целям руководства</summary>
    <p>Выберите действующее назначение, которое утвердили в разделе «Должности». Человек сразу получит роль лидера, свои задачи и права департамента. При снятии доступа они закроются.</p>
    <form onSubmit={async e => {
      e.preventDefault();
      setBusy(true);
      try {
        await goalsApi.link(key, Number(choice) || null, current);
        setNotice("Доступ обновлён.");
        setChoice("");
      } catch { setNotice("Проверьте срок и привязку. Одно назначение можно использовать только для одной должности."); }
      finally { refresh(); setBusy(false); }
    }}>
      <label>Должность в 2027 году
        <select required value={key} onChange={e => { setKey(e.target.value); setNotice(""); setChoice(""); }}>
          <option value="">Выберите должность</option>
          {board.positions.filter(p => p.key !== "chair").map(p => <option key={p.key} value={p.key}>{p.title.split(" — ")[0]}</option>)}
        </select>
      </label>
      {key && <>
        <small>Сейчас · {current ? label(current) : "Доступ не назначен"}</small>
        <label>Новое назначение
          <select required value={choice} onChange={e => setChoice(e.target.value)}>
            <option value="">Выберите действие</option>
            {current && <option value="0">Снять доступ по этой должности</option>}
            {board.appointments?.filter(a => !Object.values(board.links ?? {}).includes(a.id))
              .map(a => <option key={a.id} value={a.id}>{a.label}</option>)}
          </select>
        </label>
        {key === "deputy" && <p>Заместитель получает доступ к личным оценкам всех руководителей.</p>}
        {choice && <p>{choice === "0" ? "Снять доступ" : "Назначить"} · {label(Number(choice) || current!)}</p>}
        <button disabled={busy || !choice} type="submit">Подтвердить изменение</button>
      </>}
      <p role="status">{notice}</p>
    </form>
  </details>;
}
