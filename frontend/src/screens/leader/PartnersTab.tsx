import { useState } from "react";
import { partnersApi } from "../../api/client";
import { BottomSheet } from "../../components/BottomSheet";
import { SkeletonList } from "../../components/Skeleton";
import { useToast } from "../../components/Toast";
import { useGoals2027 } from "../../hooks/useGoals2027";
import { openOutside, selectionHaptic } from "../../telegram/webApp";
import type { PartnerCard, PartnerContact } from "../../types/leaderSpace";
import { copyText } from "../../utils/copyText";
import { pluralRu } from "../../utils/plural";
import type { Preset } from "./GiveTask";
import { field, useStep } from "./spaceShared";
import "./partners.css";

const words = (text: string) => text.toLowerCase().replace(/ё/g, "е").split(/[^\p{L}\d]+/u).filter(Boolean);
/** «заму Русского дома» must find «Заместитель директора, Русский дом»: endings are cut before comparing. */
const stem = (word: string) => /\d/.test(word) ? word : word.slice(0, word.length > 6 ? -3 : word.length > 4 ? -2 : word.length > 3 ? -1 : undefined);
const matches = (query: string, ...parts: (string | null)[]) => {
  const have = words(parts.filter(Boolean).join(" "));
  const digits = query.replace(/[\s()+.-]/g, "");
  if (/^\d{4,}$/.test(digits)) return parts.some(p => p?.replace(/\D/g, "").includes(digits));
  return words(query).every(word => have.some(h => h.startsWith(stem(word))));
};
const about = (c: PartnerContact) => [c.name, c.position, c.telegram, c.email, c.phone, c.note];

function ContactFields({ contact, optional }: { contact?: PartnerContact; optional?: boolean }) {
  return <>
    <label>Имя и фамилия<input name="name" required={!optional} maxLength={160} defaultValue={contact?.name} autoComplete="off" /></label>
    <label>Должность<input name="position" maxLength={160} placeholder="Например: заместитель директора" defaultValue={contact?.position ?? ""} autoComplete="off" /></label>
    <label>Телефон<input name="phone" type="tel" maxLength={32} placeholder="+374…" defaultValue={contact?.phone ?? ""} autoComplete="off" /></label>
    <label>Telegram<input name="telegram" maxLength={64} placeholder="@username" autoCapitalize="none" defaultValue={contact?.telegram ? "@" + contact.telegram : ""} autoComplete="off" /></label>
    <label>Почта<input name="email" type="email" maxLength={160} defaultValue={contact?.email ?? ""} autoComplete="off" /></label>
    <label>Как лучше обращаться<textarea name="note" maxLength={1000} placeholder="Например: на вы, пишите до 18:00" defaultValue={contact?.note ?? ""} /></label>
  </>;
}
const contactBody = (data: FormData) => Object.fromEntries(
  ["name", "position", "phone", "telegram", "email", "note"].map(key => [key, field(data, key)]));

function Contact({ contact, partner, onEdit, onGive }: { contact: PartnerContact; partner: PartnerCard; onEdit: () => void; onGive: (preset: Preset) => void }) {
  const toast = useToast();
  const details = [contact.phone, contact.telegram && "@" + contact.telegram, contact.email].filter(Boolean) as string[];
  return <article className="era-partner-contact">
    <div><b>{contact.name}</b>{contact.position && <small>{contact.position}</small>}</div>
    {details.length > 0 ? <>
      <div className="era-partner-ways">
        {contact.telegram && <button type="button" onClick={() => openOutside("https://t.me/" + contact.telegram)}>Telegram</button>}
        {/* WhatsApp understands only a full international number. */}
        {contact.phone?.startsWith("+") && <button type="button" onClick={() => openOutside("https://wa.me/" + contact.phone!.slice(1))}>WhatsApp</button>}
        {contact.phone && <a href={"tel:" + contact.phone}>Позвонить</a>}
        {contact.email && <a href={"mailto:" + contact.email}>Почта</a>}
      </div>
      <p className="era-partner-details">{details.join("\n")}</p>
    </> : <small>Телефона, Telegram и почты пока нет.</small>}
    {contact.note && <p className="era-space-text">{contact.note}</p>}
    <div className="era-partner-more">
      <button type="button" onClick={() => onGive({
        title: `Написать: ${contact.name}, ${partner.name}`.slice(0, 255),
        text: `Контакты в приложении: «Партнёры», карточка «${partner.name}».\n\nЧто написать: `,
      })}>Поручить</button>
      {details.length > 0 && <button type="button" onClick={async () => {
        try {
          await copyText([contact.name, [contact.position, partner.name].filter(Boolean).join(", "), ...details].join("\n"));
          toast.show("Контакт скопирован", "success");
        } catch { toast.show("Не получилось скопировать", "error"); }
      }}>Скопировать</button>}
      <button type="button" onClick={onEdit}>Изменить</button>
    </div>
  </article>;
}

function ContactForm({ partner, contact, refresh, onDone }: { partner: PartnerCard; contact?: PartnerContact; refresh: () => void; onDone: () => void }) {
  const step = useStep(refresh);
  const [removing, setRemoving] = useState(false);
  return <form className="era-partner-form" onSubmit={async e => {
    e.preventDefault();
    const body = contactBody(new FormData(e.currentTarget));
    if (await step.run(() => partnersApi.saveContact(partner.id, body, contact?.id))) onDone();
  }}>
    <ContactFields contact={contact} />
    {step.notice}
    <button type="submit" className="era-btn-primary" disabled={step.busy}>Сохранить контакт</button>
    <button type="button" disabled={step.busy} onClick={onDone}>Отмена</button>
    {contact?.can_remove && <button type="button" disabled={step.busy} onClick={async () => {
      if (!removing) { setRemoving(true); return; }
      if (await step.run(() => partnersApi.removeContact(partner.id, contact.id))) onDone();
    }}>{removing ? "Удалить насовсем?" : "Удалить контакт"}</button>}
  </form>;
}

function PartnerForm({ partner, publish, refresh, onDone, onRemoved }: {
  partner?: PartnerCard; publish: boolean; refresh: () => void; onDone: (id?: number) => void; onRemoved?: () => void;
}) {
  const step = useStep(refresh);
  const [removing, setRemoving] = useState(false);
  const fixed = !!partner && !partner.can_rename;
  const more = <>
    {!fixed && <>
      <label>Чем занимается<textarea name="description" maxLength={2000} defaultValue={partner?.description} /></label>
      <label>Сайт или страница<input name="url" maxLength={500} inputMode="url" autoCapitalize="none" defaultValue={partner?.url ?? ""} autoComplete="off" /></label>
    </>}
    <label>Заметки для руководителей<textarea name="notes" maxLength={4000} placeholder="О чём договорились, чем помогают" defaultValue={partner?.notes ?? ""} /></label>
    {publish && !partner?.issuer && <label className="era-space-check"><input type="checkbox" name="public" defaultChecked={partner?.public} />
      <span>Показывать участникам<small>Только название, описание и ссылку. Контакты и заметки видят одни руководители.</small></span></label>}
  </>;
  return <form className="era-partner-form" onSubmit={async e => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const contact = contactBody(data);
    const filled = Object.values(contact).some(Boolean);
    let id = partner?.id;
    const saved = await step.run(async () => {
      const result = await partnersApi.save({
        name: fixed ? partner.name : field(data, "org"), description: fixed ? partner.description : field(data, "description"),
        url: fixed ? partner.url ?? "" : field(data, "url"), notes: field(data, "notes"),
        public: publish && !partner?.issuer ? data.has("public") : partner?.public ?? false,
        ...(!partner && filled ? { contact } : {}),
      }, partner?.id);
      id = result.id;
    });
    if (saved) onDone(id);
  }}>
    {fixed && <p>{partner.issuer ? "Название и описание стоят в сертификатах ЭРА, поэтому здесь меняются только заметки."
      : "Эту карточку видят участники. Описание меняют Давид, Елена и внешние связи."}</p>}
    {!fixed && <label>Организация<input name="org" required minLength={2} maxLength={255} placeholder="Например: культурный центр" defaultValue={partner?.name} autoComplete="off" /></label>}
    {/* A new card starts with the person; the rest can wait. */}
    {partner ? more : <>
      <fieldset><legend>Кому писать</legend><ContactFields optional /></fieldset>
      <details><summary>Подробнее об организации</summary><div className="era-partner-form">{more}</div></details>
    </>}
    {step.notice}
    <button type="submit" className="era-btn-primary" disabled={step.busy}>{partner ? "Сохранить" : "Добавить партнёра"}</button>
    {partner && <button type="button" disabled={step.busy} onClick={() => onDone()}>Отмена</button>}
    {partner?.can_remove && <button type="button" disabled={step.busy} onClick={async () => {
      if (!removing) { setRemoving(true); return; }
      if (await step.run(() => partnersApi.remove(partner.id))) onRemoved?.();
    }}>{removing ? "Точно убрать карточку?" : "Убрать карточку"}</button>}
  </form>;
}

type Mode = { kind: "card" } | { kind: "edit" } | { kind: "contact"; id?: number };

/** Who to write to: a partner organisation, its people and one tap to reach them. */
export function PartnersTab({ onGive }: { onGive: (preset: Preset) => void }) {
  const { data, refresh, failed, denied } = useGoals2027(partnersApi.board);
  const [query, setQuery] = useState("");
  const [sheet, setSheet] = useState<number | "new" | null>(null);
  const [mode, setMode] = useState<Mode>({ kind: "card" });
  if (denied) return <p>Партнёров видят руководители с действующим назначением.</p>;
  if (!data) return failed ? <button type="button" onClick={refresh}>Повторить загрузку партнёров</button>
    : <div role="status" aria-label="Загружаем партнёров"><SkeletonList count={3} /></div>;

  const open = (next: number | "new") => { selectionHaptic(); setMode({ kind: "card" }); setSheet(next); };
  const card = data.partners.find(p => p.id === sheet);
  const search = words(query).length > 0;
  const found = data.partners.map(p => ({ p, people: p.contacts.filter(c => matches(query, p.name, ...about(c))) }))
    .filter(({ p, people }) => people.length || matches(query, p.name, p.description, p.notes));
  const line = (p: PartnerCard, people: PartnerContact[]) => {
    const shown = search && people.length ? people : p.contacts;
    if (!shown.length) return "Контактов пока нет";
    const [first] = shown, rest = shown.length - 1;
    return [first.name, first.position].filter(Boolean).join(", ") + (rest ? ` и ещё ${rest}` : "");
  };
  const edited = mode.kind === "contact" ? card?.contacts.find(c => c.id === mode.id) : undefined;
  const title = sheet === "new" ? "Новый партнёр" : mode.kind === "contact" ? (mode.id ? "Контакт" : "Новый контакт") : card?.name ?? "Партнёр";

  return <>
    <div className="era-partner-head">
      <input type="search" aria-label="Найти партнёра или человека" placeholder="Имя или организация" value={query} maxLength={80}
        onChange={e => setQuery(e.target.value)} />
      <button type="button" onClick={() => open("new")}>＋ Добавить</button>
    </div>
    {found.length > 0 ? <div className="era-desk-list">
      {found.map(({ p, people }) => <button type="button" key={p.id} className="era-desk-row era-partner-row" onClick={() => open(p.id)}>
        <span><b>{p.name}</b><small>{line(p, people)}</small></span>
        {p.contacts.length > 0 && <span className="era-desk-load"><i>{p.contacts.length} {pluralRu(p.contacts.length, "контакт", "контакта", "контактов")}</i></span>}
      </button>)}
    </div> : <p role="status">{search ? "Никого не нашли. Попробуйте название организации или добавьте карточку." : "Партнёров пока нет. Добавьте первую организацию и человека, которому писать."}</p>}

    <BottomSheet open={sheet !== null} title={title} onClose={() => setSheet(null)}>
      <div className="h1era era-desk era-partner" key={`${sheet}:${mode.kind}:${mode.kind === "contact" ? mode.id : ""}`}>
        {typeof sheet === "number" && !card && <p role="status">Загружаем карточку…</p>}
        {sheet === "new" && <PartnerForm publish={data.can.publish} refresh={refresh} onDone={id => { setMode({ kind: "card" }); setQuery(""); setSheet(id ?? null); }} />}
        {card && mode.kind === "edit" && <PartnerForm partner={card} publish={data.can.publish} refresh={refresh}
          onDone={() => setMode({ kind: "card" })} onRemoved={() => setSheet(null)} />}
        {card && mode.kind === "contact" && <ContactForm partner={card} contact={edited} refresh={refresh} onDone={() => setMode({ kind: "card" })} />}
        {card && mode.kind === "card" && <>
          {card.description && <p className="era-space-text">{card.description}</p>}
          {card.url && <button type="button" className="era-partner-link" onClick={() => openOutside(card.url!)}>{card.url.replace(/^https?:\/\//, "")}</button>}
          {card.contacts.map(c => <Contact key={c.id} contact={c} partner={card} onEdit={() => setMode({ kind: "contact", id: c.id })}
            onGive={preset => { setSheet(null); onGive(preset); }} />)}
          {!card.contacts.length && <p>Пока некому писать. Добавьте человека, с которым держите связь.</p>}
          <button type="button" className={card.contacts.length ? undefined : "era-btn-primary"} onClick={() => setMode({ kind: "contact" })}>＋ Контакт</button>
          {card.notes && <section className="era-desk-group"><h4>Заметки</h4><p className="era-space-text">{card.notes}</p></section>}
          <button type="button" className="era-partner-link" onClick={() => setMode({ kind: "edit" })}>Изменить карточку</button>
          <small>{card.public ? "Участники видят название, описание и ссылку. Контакты и заметки видят только руководители." : "Карточку видят только руководители."}</small>
        </>}
      </div>
    </BottomSheet>
  </>;
}
