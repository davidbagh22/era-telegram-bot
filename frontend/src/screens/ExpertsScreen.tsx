import { FormEvent, useMemo, useState } from "react";
import { EmptyState } from "../components/EmptyState";
import { MonoLabel } from "../components/MonoLabel";
import { SkeletonList } from "../components/Skeleton";
import { useAsync } from "../hooks/useAsync";
import {
  describeActionError,
  fetchPublishedExperts,
  suggestExpert,
  type PublishedExpert,
} from "../api/client";

type ExpertsTab = "for_you" | "experts" | "library";

interface ExpertsScreenProps {
  onBack?: () => void;
}

const TABS: { key: ExpertsTab; label: string }[] = [
  { key: "for_you", label: "Для тебя" },
  { key: "experts", label: "Эксперты" },
  { key: "library", label: "Библиотека" },
];

const SUGGEST_INTRO =
  "ЭРА — Объединение лидеров и культурных инициатив. Мы объединяем молодёжь с людьми, чьи знания помогают создавать проекты. Знаете преподавателя, исследователя, предпринимателя или другого специалиста? Предложите кандидатуру. Мы свяжемся с ним только после проверки предложения и при наличии правомерного основания.";

function ExpertCard({ expert }: { expert: PublishedExpert }) {
  const meta = [expert.title, expert.organization].filter(Boolean).join(" · ");
  return (
    <article
      style={{
        padding: "0.9rem 1rem",
        border: "1px solid var(--era-border)",
        borderRadius: "1rem",
        background: "var(--era-surface, transparent)",
        display: "grid",
        gap: "0.35rem",
      }}
    >
      <strong style={{ display: "block", fontSize: "1rem" }}>{expert.display_name}</strong>
      {meta ? <p className="era-discover-copy" style={{ margin: 0 }}>{meta}</p> : null}
      {expert.topics ? (
        <p className="era-discover-copy" style={{ margin: 0 }}>
          Темы: {expert.topics}
        </p>
      ) : null}
      {expert.bio_short ? (
        <p className="era-discover-copy" style={{ margin: "0.15rem 0 0" }}>
          {expert.bio_short}
        </p>
      ) : null}
    </article>
  );
}

function SuggestExpertForm({ onDone }: { onDone?: () => void }) {
  const [expertName, setExpertName] = useState("");
  const [field, setField] = useState("");
  const [whyInteresting, setWhyInteresting] = useState("");
  const [contactPrivate, setContactPrivate] = useState("");
  const [links, setLinks] = useState("");
  const [consentGiven, setConsentGiven] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [doneName, setDoneName] = useState<string | null>(null);

  const canSubmit = useMemo(
    () =>
      Boolean(
        expertName.trim() &&
          field.trim() &&
          whyInteresting.trim() &&
          contactPrivate.trim() &&
          consentGiven &&
          !submitting,
      ),
    [expertName, field, whyInteresting, contactPrivate, consentGiven, submitting],
  );

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!canSubmit) return;
    setSubmitting(true);
    setError(null);
    try {
      const ack = await suggestExpert({
        expert_name: expertName.trim(),
        field: field.trim(),
        why_interesting: whyInteresting.trim(),
        contact_private: contactPrivate.trim(),
        consent_given: true,
        links: links.trim() || null,
      });
      setDoneName(ack.expert_name);
      setExpertName("");
      setField("");
      setWhyInteresting("");
      setContactPrivate("");
      setLinks("");
      setConsentGiven(false);
      onDone?.();
    } catch (err) {
      setError(describeActionError(err));
    } finally {
      setSubmitting(false);
    }
  };

  if (doneName) {
    return (
      <EmptyState
        title="Предложение принято"
        text={`Спасибо. Кандидатура «${doneName}» отправлена на проверку. Контакт увидят только уполномоченные сотрудники ЭРА.`}
        actionLabel="Предложить ещё"
        onAction={() => setDoneName(null)}
      />
    );
  }

  return (
    <form
      onSubmit={(event) => void handleSubmit(event)}
      style={{
        display: "grid",
        gap: "0.75rem",
        padding: "0.95rem 1rem",
        border: "1px solid var(--era-border)",
        borderRadius: "1rem",
        background: "var(--era-surface, transparent)",
      }}
    >
      <div style={{ display: "grid", gap: "0.35rem" }}>
        <strong>Предложить эксперта</strong>
        <p className="era-discover-copy" style={{ margin: 0 }}>
          {SUGGEST_INTRO}
        </p>
      </div>
      <label style={{ display: "grid", gap: "0.3rem" }}>
        <span className="era-discover-copy">Имя</span>
        <input
          value={expertName}
          onChange={(event) => setExpertName(event.target.value)}
          maxLength={200}
          required
          autoComplete="name"
        />
      </label>
      <label style={{ display: "grid", gap: "0.3rem" }}>
        <span className="era-discover-copy">Сфера</span>
        <input
          value={field}
          onChange={(event) => setField(event.target.value)}
          maxLength={200}
          required
          placeholder="Например: образование, культура, технологии"
        />
      </label>
      <label style={{ display: "grid", gap: "0.3rem" }}>
        <span className="era-discover-copy">Чем интересен</span>
        <textarea
          value={whyInteresting}
          onChange={(event) => setWhyInteresting(event.target.value)}
          maxLength={4000}
          required
          rows={3}
        />
      </label>
      <label style={{ display: "grid", gap: "0.3rem" }}>
        <span className="era-discover-copy">Публичный профессиональный контакт или способ связи</span>
        <input
          value={contactPrivate}
          onChange={(event) => setContactPrivate(event.target.value)}
          maxLength={500}
          required
          placeholder="Только для проверки командой ЭРА"
        />
      </label>
      <label style={{ display: "grid", gap: "0.3rem" }}>
        <span className="era-discover-copy">Ссылки (необязательно)</span>
        <input
          value={links}
          onChange={(event) => setLinks(event.target.value)}
          maxLength={2000}
          placeholder="Сайт, профиль, материалы"
        />
      </label>
      <label style={{ display: "flex", gap: "0.55rem", alignItems: "flex-start" }}>
        <input
          type="checkbox"
          checked={consentGiven}
          onChange={(event) => setConsentGiven(event.target.checked)}
          style={{ marginTop: "0.2rem" }}
        />
        <span className="era-discover-copy">
          Подтверждаю, что могу передать этот контакт ЭРА для проверки предложения. Без согласия форма не отправится.
        </span>
      </label>
      {error ? (
        <p style={{ margin: 0, color: "var(--era-error)", fontSize: "0.85rem" }}>{error}</p>
      ) : null}
      <button type="submit" className="era-btn-primary" disabled={!canSubmit}>
        {submitting ? "Отправляю…" : "Отправить предложение"}
      </button>
    </form>
  );
}

export function ExpertsScreen({ onBack }: ExpertsScreenProps) {
  const [tab, setTab] = useState<ExpertsTab>("for_you");
  const [showSuggest, setShowSuggest] = useState(false);
  const list = useAsync(fetchPublishedExperts, []);

  const preview = list.status === "ready" ? list.data.slice(0, 3) : [];

  return (
    <div className="era-page era-discover-page" style={{ padding: "1.25rem", display: "grid", gap: "1rem" }}>
      <header style={{ display: "grid", gap: "0.35rem" }}>
        {onBack ? (
          <button type="button" className="era-btn-ghost" onClick={onBack} style={{ justifySelf: "start", minHeight: 44 }}>
            Назад
          </button>
        ) : null}
        <MonoLabel>Лента ЭРА</MonoLabel>
        <h1>Эксперты</h1>
        <p className="era-discover-copy">
          Знания, вопросы и встречи с людьми, чьи опыт и материалы помогают молодёжи. Публикуется только после согласия и проверки.
        </p>
      </header>

      <div className="era-discover-tabs" role="tablist" aria-label="Разделы экспертов">
        {TABS.map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={tab === item.key}
            aria-pressed={tab === item.key}
            onClick={() => {
              setTab(item.key);
              setShowSuggest(false);
            }}
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === "for_you" ? (
        <section style={{ display: "grid", gap: "0.85rem" }}>
          <p className="era-discover-copy" style={{ margin: 0 }}>
            Здесь появятся подборки вроде «Эксперт недели» и «Вопрос недели» только после редакционного утверждения. Пока можно смотреть опубликованные профили и предложить специалиста.
          </p>
          <button
            type="button"
            className="era-btn-primary"
            onClick={() => setShowSuggest((value) => !value)}
            style={{ justifySelf: "start", minHeight: 44 }}
          >
            {showSuggest ? "Скрыть форму" : "Предложить эксперта"}
          </button>
          {showSuggest ? <SuggestExpertForm onDone={() => undefined} /> : null}
          {list.status === "loading" ? <SkeletonList count={2} /> : null}
          {list.status === "error" ? (
            <EmptyState
              title="Не удалось загрузить ленту"
              text="Проверьте соединение и попробуйте ещё раз."
              actionLabel="Повторить"
              onAction={list.reload}
            />
          ) : null}
          {list.status === "ready" && preview.length === 0 ? (
            <EmptyState
              title="Пока нет опубликованных материалов"
              text="Когда появятся согласованные профили, они отобразятся здесь для участников и лидеров."
            />
          ) : null}
          {preview.length > 0 ? (
            <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "0.75rem" }}>
              {preview.map((expert) => (
                <li key={expert.id}>
                  <ExpertCard expert={expert} />
                </li>
              ))}
            </ul>
          ) : null}
          {list.status === "ready" && list.data.length > preview.length ? (
            <button
              type="button"
              className="era-btn-ghost"
              onClick={() => setTab("experts")}
              style={{ justifySelf: "start", minHeight: 44 }}
            >
              Все эксперты
            </button>
          ) : null}
        </section>
      ) : null}

      {tab === "experts" ? (
        <section style={{ display: "grid", gap: "0.85rem" }}>
          <button
            type="button"
            className="era-btn-primary"
            onClick={() => setShowSuggest((value) => !value)}
            style={{ justifySelf: "start", minHeight: 44 }}
          >
            {showSuggest ? "Скрыть форму" : "Предложить эксперта"}
          </button>
          {showSuggest ? <SuggestExpertForm /> : null}
          {list.status === "loading" ? <SkeletonList count={3} /> : null}
          {list.status === "error" ? (
            <EmptyState
              title="Не удалось загрузить экспертов"
              text="Проверьте соединение и попробуйте ещё раз."
              actionLabel="Повторить"
              onAction={list.reload}
            />
          ) : null}
          {list.status === "ready" && list.data.length === 0 ? (
            <EmptyState
              title="Пока нет опубликованных экспертов"
              text="Раздел готов. Когда появятся согласованные профили, они отобразятся здесь."
            />
          ) : null}
          {list.status === "ready" && list.data.length > 0 ? (
            <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "0.75rem" }}>
              {list.data.map((expert) => (
                <li key={expert.id}>
                  <ExpertCard expert={expert} />
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      ) : null}

      {tab === "library" ? (
        <EmptyState
          title="Библиотека ещё собирается"
          text="Статьи, презентации и материалы экспертов появятся здесь после согласования. Черновики участникам не показываются."
        />
      ) : null}
    </div>
  );
}
