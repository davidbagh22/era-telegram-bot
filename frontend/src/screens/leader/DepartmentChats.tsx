import { useState } from "react";
import { ApiError, goalsApi } from "../../api/client";
import type { Board, Department } from "../../types/goals2027";

const errors: Record<string, string> = {
  use_chat_command: "Ссылка-приглашение не подходит. Для закрытой группы выберите её в боте или используйте команду в нужной теме.",
  bot_unavailable: "Бот недоступен для проверки чата.",
  bot_cannot_write: "Разрешите боту отправлять сообщения в эту группу.",
  group_required: "Можно привязать только группу.",
  org_chat_reserved: "Совет и служебные чаты нельзя привязывать к этому департаменту.",
  team_mismatch: "Название группы не совпадает с выбранным департаментом.",
  private_group_required: "Для этого департамента нужна закрытая группа.",
  already_bound: "Этот чат или тема уже привязаны к другому департаменту.",
  binding_changed: "Привязка изменилась. Проверьте её ещё раз.",
  unbind_first: "Сначала отключите прежний чат.",
  delivery_disabled: "Отправка отключена.",
};

type Props = { available: boolean; refresh: () => void };

function Destination({ item, available, refresh }: Props & { item: Department }) {
  const [target, setTarget] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [action, setAction] = useState<"enable" | "unbind" | null>(null);
  const chat = item.chat;
  async function change(kind: "bind" | "enable" | "pause" | "unbind") {
    setBusy(true);
    setError("");
    try {
      if (kind === "bind") await goalsApi.bind(item.id, target.trim());
      else if (chat) await goalsApi.configure(item.id, chat.revision, kind);
      setAction(null);
      refresh();
    } catch (err) {
      setError((err instanceof ApiError && errors[err.message]) || "Проверьте адрес и доступ бота к группе.");
      refresh();
    } finally { setBusy(false); }
  }
  return <details>
    <summary>{item.name} · {!chat ? "Нет чата" : chat.enabled && available ? "Включено" : "На паузе"}</summary>
    {!chat ? <form onSubmit={e => { e.preventDefault(); void change("bind"); }}>
      <label>Ссылка на группу или номер чата
        <input placeholder="https://t.me/…" required value={target} maxLength={128} onChange={e => setTarget(e.target.value)} />
      </label>
      <button type="submit" disabled={busy}>Проверить и привязать без отправки</button>
      <small>Для привязки конкретной темы или другой группы добавьте бота и отправьте там от своего имени</small>
      <code>/era_chat {item.id}</code>
      <button type="button" onClick={refresh}>Проверить привязку</button>
    </form> : <>
      <p><b>{chat.name}</b> · {chat.id}{chat.topic ? " · тема №" + chat.topic : ""}</p>
      {action ? <>
        <p>{action === "enable" ? "Направлять новые открытые задания этого департамента в выбранный чат?" : "Отвязать этот чат и отменить ожидающие отправки?"}</p>
        <div className="h1era-pair">
          <button type="button" disabled={busy} onClick={() => void change(action)}>Подтвердить</button>
          <button type="button" onClick={() => setAction(null)}>Назад</button>
        </div>
      </> : <div className="h1era-pair">
        {chat.enabled ? <button type="button" disabled={busy} onClick={() => void change("pause")}>Приостановить</button> :
          <button type="button" disabled={busy || !available} onClick={() => setAction("enable")}>Включить отправку</button>}
        <button type="button" disabled={busy} onClick={() => setAction("unbind")}>Отвязать</button>
      </div>}
    </>}
    {error && <p role="alert">{error}</p>}
  </details>;
}

export function DepartmentChats({ items, available, refresh, pickerBot }: Props & {
  items: Department[]; pickerBot?: string;
}) {
  return <details>
    <summary>Чаты департаментов</summary>
    <p>Каждому департаменту можно назначить свою группу или тему. Туда попадут только новые открытые задания. Личные поручения останутся в личной переписке.</p>
    <p>Для «Проектной деятельности» и «Развития сообщества» выберите закрытую группу без тем в личном чате бота. Ссылка-приглашение не нужна.</p>
    {pickerBot && /^[A-Za-z][A-Za-z0-9_]{4,31}$/.test(pickerBot) &&
      <a className="h1era-picker" href={`https://t.me/${pickerBot}?start=era_chats`}>Выбрать группу в Telegram</a>}
    <small>Команда для личного чата — <code>/era_chats</code>. После подтверждения вернитесь сюда и обновите список.</small>
    <button type="button" onClick={refresh}>Обновить список групп</button>
    {!available && <small>Отправка отключена. Привязка сама по себе ничего не публикует.</small>}
    <details><summary>Как выглядит задание в чате</summary>
      <b>Задание ЭРА · Встреча новичков</b>
      <p>Помочь провести знакомство с командой.</p>
      <small>Баллы — 80<br />Срок — 15.02.2027 в 18:00 по Еревану</small>
    </details>
    {items.map(item => <Destination key={item.id + ":" + (item.chat?.revision ?? "")} item={item} available={available} refresh={refresh} />)}
    {!items.length && <p>Департаментов пока нет. Бот предложит создать выбранный департамент перед привязкой.</p>}
  </details>;
}

export function DepartmentTask({ routes }: { routes: Board["routes"] }) {
  const [draft, setDraft] = useState<{ revision: string; title: string; description: string;
    deadline: string; points: number; capacity: number } | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const route = routes.find(r => r.revision === draft?.revision);
  return <details>
    <summary>Задание департаменту</summary>
    <p>Открытое задание появится в приложении и в одном выбранном чате.</p>
    <form onChange={() => { setDraft(null); setStatus(""); }} onSubmit={e => {
      e.preventDefault();
      const values = new FormData(e.currentTarget);
      setDraft({ revision: String(values.get("department")), title: String(values.get("title")).trim(),
        description: String(values.get("description")).trim(), deadline: String(values.get("deadline")) + ":00+04:00",
        points: Number(values.get("points")), capacity: Number(values.get("capacity")) });
    }}>
      <fieldset disabled={busy} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
        <label>Департамент и чат<select required name="department" defaultValue="">
          <option value="">Выберите получателя</option>
          {routes.map(r => <option value={r.revision} key={r.revision}>
            {r.department} · {r.chat}{r.topic ? " · тема №" + r.topic : ""}
          </option>)}
        </select></label>
        <label>Задание<input name="title" maxLength={255} required /></label>
        <label>Описание<textarea name="description" maxLength={3500} required /></label>
        <label>Срок по Еревану<input name="deadline" type="datetime-local" required /></label>
        <div className="h1era-grid">
          <label>Мест<input name="capacity" type="number" defaultValue={1} min={1} max={50} required /></label>
          <label>Баллы<select name="points" defaultValue={80}>{[40, 80, 150, 200].map(n => <option key={n}>{n}</option>)}</select></label>
        </div>
      </fieldset>
      <button type="submit" disabled={busy}>Предпросмотр</button>
      {draft && !route && <p>Привязка изменилась. Выберите чат заново.</p>}
      {draft && route && <>
        <b>{route.department} · {route.chat}{route.topic ? " · тема №" + route.topic : ""}</b>
        <p style={{ whiteSpace: "pre-wrap" }}>Задание ЭРА · {draft.title}{"\n\n"}{draft.description}{"\n\n"}Баллы — {draft.points}{"\n"}
          Срок — {new Date(draft.deadline).toLocaleString("ru-RU", { timeZone: "Asia/Yerevan", dateStyle: "short", timeStyle: "short" })} по Еревану</p>
        <button type="button" disabled={busy} onClick={async e => {
          const form = e.currentTarget.form;
          setBusy(true);
          try {
            const result = await goalsApi.announce(route.id, draft);
            setStatus("Задание №" + result.id + " создано и поставлено в очередь.");
            form?.reset();
          } catch { setStatus("Отправка не подтверждена. Проверьте список заданий и привязку чата."); }
          finally { setDraft(null); setBusy(false); }
        }}>Создать и отправить в этот чат</button>
      </>}
      <p role="status">{status}</p>
    </form>
  </details>;
}
