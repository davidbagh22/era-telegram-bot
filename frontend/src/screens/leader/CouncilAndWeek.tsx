import { useState } from "react";
import { ApiError, goalsApi } from "../../api/client";
import { localDate, localTime } from "../../hooks/useGoals2027";
import type { Board } from "../../types/goals2027";

type Props = { board: Board; refresh: () => void };
function field(form: FormData, key: string) {
  return String(form.get(key) ?? "").trim();
}

export function Week({ board, refresh }: Props) {
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const day = board.as_of.slice(0, 10);
  if (day < "2027-01-01" || day > "2027-06-30") return <p>Отчёты за полугодие принимаются с 1 января по 30 июня 2027 года.</p>;
  return <details><summary>Отчёт за текущую неделю</summary>
    <form onSubmit={async e => {
      e.preventDefault();
      const form = new FormData(e.currentTarget);
      setBusy(true);
      try {
        await goalsApi.week({ result: field(form, "result"), next_step: field(form, "next"), help: field(form, "help"), risk: form.get("risk") === "on" });
        setNotice("Отчёт сохранён. Он доступен Давиду и Елене.");
        refresh();
      } catch (err) {
        setNotice(err instanceof ApiError && err.message === "use_weekly_pulse" ? "Для этой недели уже открыт «Пульс недели». Отправьте отчёт там." : "Отчёт не сохранён. Проверьте данные.");
      } finally { setBusy(false); }
    }}>
      <label>Что готово?
        <textarea required name="result" maxLength={1000} rows={3} defaultValue={board.tasks.completed
          .filter(t => t.report_result).map(t => t.title).join("\n").slice(0, 1000)} />
      </label>
      <label>Что дальше, кто отвечает и к какому сроку?
        <textarea required name="next" maxLength={500} rows={3} defaultValue={board.tasks.week
          .filter(t => !board.tasks.review.some(r => r.id === t.id) && !board.tasks.late.some(r => r.id === t.id))
          .map(t => t.due ? t.title + " · " + localDate(t.due) + " в " + localTime(t.due) : t.title)
          .join("\n").slice(0, 500)} />
      </label>
      <label>Где нужна помощь?<textarea name="help" maxLength={1000} /></label>
      <label><input type="checkbox" name="risk" /> Серьёзный риск — сообщить Елене сразу</label>
      <button type="submit" disabled={busy}>Сохранить отчёт</button>
      <p role="status">{notice}</p>
    </form>
  </details>;
}

const votes = ["За", "Против", "Воздержались", "Самоотводы"];

function Proposal({ refresh }: { refresh: () => void }) {
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  return <details><summary>Новый вопрос протокола</summary>
    <form onSubmit={async e => {
      e.preventDefault();
      const element = e.currentTarget;
      const form = new FormData(element);
      setBusy(true);
      try {
        const response = await goalsApi.minutes({
          reference: field(form, "ref"), meeting: field(form, "when") + ":00+04:00",
          circulated: field(form, "sent") + ":00+04:00", participants: field(form, "participants"),
          speaker: field(form, "speaker"), materials: field(form, "materials"), proposal: field(form, "proposal"),
          votes: votes.map(v => Number(form.get(v))),
        });
        setNotice(response.late ? "Сохранено. Материалы направлены позже срока." : "Передано на решение председателя.");
        element.reset();
        refresh();
      } catch { setNotice("Проверьте номер вопроса, дату заседания и число голосов."); }
      finally { setBusy(false); }
    }}>
      <label>Номер заседания и вопроса<input required name="ref" placeholder="01 / 03" maxLength={80} /></label>
      <label>Заседание по Еревану<input required type="datetime-local" name="when" /></label>
      <label>Когда отправили повестку и материалы<input required type="datetime-local" name="sent" /></label>
      <label>Участники<textarea name="participants" required maxLength={1600} /></label>
      <label>Материалы<textarea name="materials" required maxLength={1000} /></label>
      <label>Докладчик<input required name="speaker" maxLength={160} /></label>
      <label>Предложение<textarea name="proposal" required maxLength={1500} /></label>
      <small>Учитывайте до семи решающих голосов. У секретаря и представителя проектов совещательный голос.</small>
      <div className="h1era-grid">{votes.map(v => <label key={v}>{v}
        <input type="number" name={v} min={0} max={7} required defaultValue={0} />
      </label>)}</div>
      <button disabled={busy} type="submit">Передать на утверждение</button>
      <p role="status">{notice}</p>
    </form>
  </details>;
}

function Decision({ itemId, board, refresh }: Props & { itemId: number }) {
  const [approve, setApprove] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return <form onSubmit={async e => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const body = { approve, reason: field(form, "reason"), ...(approve ? {
      title: field(form, "title"), result: field(form, "result"), executor: Number(form.get("executor")),
      deadline: field(form, "deadline") + ":00+04:00",
    } : {}) };
    setBusy(true);
    try { await goalsApi.decide(itemId, body); refresh(); }
    catch { setError("Проверьте срок и добавьте обоснование, если решение расходится с большинством."); }
    finally { setBusy(false); }
  }}>
    <select aria-label="Решение" value={approve ? "yes" : "no"} onChange={e => setApprove(e.target.value === "yes")}>
      <option value="yes">Утвердить и создать поручение</option><option value="no">Отклонить</option>
    </select>
    <label>Обоснование решения<textarea name="reason" maxLength={1500} /></label>
    {approve && <>
      <label>Поручение<input required name="title" maxLength={255} /></label>
      <label>Исполнитель
        <select name="executor" required defaultValue="">
          <option value="">Выберите участника</option>
          {board.executors?.map(u => <option key={u.id} value={u.id}>{u.name} · №{u.id}</option>)}
        </select>
      </label>
      <label>Срок по Еревану<input name="deadline" type="datetime-local" required /></label>
      <label>Ожидаемый результат<textarea name="result" required maxLength={2000} /></label>
    </>}
    <small>После подтверждения решение и версия протокола будут зафиксированы.</small>
    <button disabled={busy} type="submit">Подтвердить решение</button>
    {error && <p role="alert">{error}</p>}
  </form>;
}

export function Minutes({ board, refresh }: Props) {
  const [error, setError] = useState("");
  if (!board.minutes) return <p>Ваши поручения по решениям Совета появятся в личных задачах. Полный протокол доступен председателю, заместителю и секретарю.</p>;
  return <>
    {board.can_record && <Proposal refresh={refresh} />}
    {board.minutes.length === 0 && <p>За полугодие пока нет протоколов.</p>}
    {board.minutes.map(item => <details key={item.id}>
      <summary>№ {item.ref} · {item.data.meeting} · {item.final ? "Решение принято" : "На утверждении"}</summary>
      <p>{item.data.speaker} · {item.data.proposal}</p>
      <small>Участники · {item.data.participants}</small>
      <small>Материалы · {item.data.materials}</small>
      <small>Отправлены {item.data.circulated} · {item.data.late ? "Нарушен срок 24 часа" : "В срок"}</small>
      <p>{votes.map((v, i) => v + " — " + item.data.votes[i]).join(" · ")}</p>
      {item.task && <p>Создано поручение №{item.task}</p>}
      {item.final ? <button type="button" onClick={async () => {
        try {
          const file = URL.createObjectURL(await goalsApi.pdf(item.id));
          const a = document.createElement("a");
          a.href = file;
          a.download = "ERA-" + item.id + "-v1.pdf";
          a.click();
          window.setTimeout(() => URL.revokeObjectURL(file), 60000);
        } catch { setError("Не удалось открыть документ. Проверьте доступ."); }
      }}>Скачать протокол в PDF</button> : board.roles.includes("chair") && <Decision itemId={item.id} board={board} refresh={refresh} />}
    </details>)}
    {error && <p role="alert">{error}</p>}
  </>;
}
