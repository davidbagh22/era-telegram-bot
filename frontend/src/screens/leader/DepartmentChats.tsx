import { useState } from "react";
import { ApiError, goalsApi } from "../../api/client";
import type { Department } from "../../types/goals2027";

const errors: Record<string, string> = {
  use_chat_command: "Для закрытой группы или темы используйте команду ниже.",
  bot_unavailable: "Бот недоступен для проверки чата.",
  bot_cannot_write: "Разрешите боту отправлять сообщения в эту группу.",
  group_required: "Можно привязать только группу.",
  org_chat_reserved: "Общий чат и чат руководителей заняты.",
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
      <small>Для закрытой группы или конкретной темы добавьте бота и отправьте там от своего имени</small>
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

export function DepartmentChats({ items, available, refresh }: Props & { items: Department[] }) {
  return <details>
    <summary>Чаты департаментов</summary>
    <p>Каждому департаменту можно назначить свою группу или тему. Туда попадут только новые открытые задания. Личные поручения останутся в личной переписке.</p>
    {!available && <small>Отправка отключена. Привязка сама по себе ничего не публикует.</small>}
    <details><summary>Как выглядит задание в чате</summary>
      <b>Задание ЭРА · Встреча новичков</b>
      <p>Помочь провести знакомство с командой.</p>
      <small>Баллы — 80<br />Срок — 15.02.2027 в 18:00 по Еревану</small>
    </details>
    {items.map(item => <Destination key={item.id + ":" + (item.chat?.revision ?? "")} item={item} available={available} refresh={refresh} />)}
    {!items.length && <p>В структуре пока нет департаментов.</p>}
  </details>;
}
