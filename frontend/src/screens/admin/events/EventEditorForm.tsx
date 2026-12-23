import { useState } from "react";
import type { ReactNode } from "react";
import type { AdminEventDraft } from "../../../api/adminEvents";

export interface EventEditorFormProps {
  draft: AdminEventDraft;
  posterUrl: string | null;
  busy: boolean;
  saving: boolean;
  saveLabel: string;
  error: string | null;
  mode: "create" | "edit";
  onChange: (recipe: (current: AdminEventDraft) => AdminEventDraft) => void;
  onClose: () => Promise<void> | void;
  onSubmit: () => Promise<void>;
  onPoster: (file: File | null) => Promise<void>;
  onOpenWizard?: () => void;
  /** Optional: topic actions only for published events. */
  onTopicAction?: (action: "close" | "reopen") => Promise<void>;
  topicConfirm?: "close" | "reopen" | null;
  onTopicConfirmChange?: (value: "close" | "reopen" | null) => void;
}

const firstLine = (text: string) => text.split("\n").find((line) => line.trim())?.trim().slice(0, 255) ?? "";

function yerevanInputTime(value: string | null | undefined): string {
  if (!value) return "";
  if (!/(?:Z|[+-][0-9]{2}:[0-9]{2})$/i.test(value)) return value.slice(0, 16);
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value.slice(0, 16);
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Yerevan",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(date).replace(" ", "T");
}

/** One screen for create and edit: essential fields + «Ещё» for rare settings. */
export function EventEditorForm({
  draft,
  posterUrl,
  busy,
  saving,
  saveLabel,
  error,
  mode,
  onChange,
  onClose,
  onSubmit,
  onPoster,
  onOpenWizard,
  onTopicAction,
  topicConfirm = null,
  onTopicConfirmChange,
}: EventEditorFormProps) {
  const [preview, setPreview] = useState(false);
  const [photoError, setPhotoError] = useState<string | null>(null);
  const complete = mode === "create" && draft.is_complete && draft.status !== "draft";
  const valid = Boolean(
    draft.full_description.trim()
    && draft.title.trim()
    && draft.title !== "Новое мероприятие"
    && draft.event_date
    && draft.event_time
    && draft.location.trim(),
  );

  const poster = async (file: File | null) => {
    if (file && (!new Set(["image/jpeg", "image/png", "image/webp"]).has(file.type) || file.size > 5 * 1024 * 1024)) {
      setPhotoError("Выберите JPG, PNG или WEBP размером до 5 МБ.");
      return;
    }
    setPhotoError(null);
    await onPoster(file);
  };

  const updateText = (text: string) => onChange((current) => {
    const title = !current.title || current.title === "Новое мероприятие" || current.title === firstLine(current.full_description)
      ? firstLine(text)
      : current.title;
    const lines = text.trim().split("\n");
    const body = lines[0]?.trim() === title ? lines.slice(1).join("\n").trim() : text.trim();
    return { ...current, title, full_description: text, short_description: (body || text.trim()).slice(0, 1000) };
  });

  const heading = complete
    ? "Мероприятие опубликовано"
    : preview
      ? "Проверьте анонс"
      : mode === "edit"
        ? "Данные мероприятия"
        : "Новое мероприятие";

  if (complete) {
    return (
      <div data-testid="event-editor-form" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        <h2 style={{ margin: 0 }}>{heading}</h2>
        <h3 style={{ margin: 0 }}>{draft.title}</h3>
        <p style={{ margin: 0 }}>
          {draft.announcement_status === "sent"
            ? `Анонс${draft.has_poster ? " с афишей" : ""} отправлен в тему «Мероприятия».`
            : draft.announcement_status === "needs_attention"
              ? "Событие сохранено. Отправка анонса не подтверждена — проверьте тему «Мероприятия» перед повторной отправкой."
              : "Событие опубликовано. Анонс ожидает отправки; создавать мероприятие повторно не нужно."}
        </p>
        <button type="button" className="era-btn-primary" onClick={() => void onClose()}>Готово</button>
      </div>
    );
  }

  return (
    <div data-testid="event-editor-form" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
        <h2 style={{ margin: 0 }}>{heading}</h2>
        <button type="button" aria-label={mode === "edit" ? "Закрыть" : "Сохранить и закрыть"} disabled={busy || saving} onClick={() => void onClose()}>
          ✕
        </button>
      </div>

      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (!valid) return;
          if (mode === "create" && !preview) {
            setPreview(true);
            return;
          }
          void onSubmit();
        }}
      >
        <fieldset disabled={busy} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
          {preview ? (
            <>
              {draft.has_poster && posterUrl && (
                <img alt="Афиша мероприятия" src={posterUrl} style={{ width: "100%", maxHeight: 300, objectFit: "contain", borderRadius: "0.8rem" }} />
              )}
              {draft.full_description.split("\n")[0]?.trim() !== draft.title.trim() && <h3>{draft.title}</h3>}
              <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{draft.full_description}</p>
              <p>
                📅 {draft.event_date.split("-").reverse().join(".")} · {draft.event_time.slice(0, 5)}
                <br />
                📍 {draft.location}
              </p>
              <p style={{ color: "var(--era-text-muted)" }}>
                {draft.registration_url
                  ? "Запись пройдёт по внешней ссылке организаторов."
                  : draft.registration_required
                    ? "Регистрация откроется в Mini App."
                    : "Регистрация не требуется."}
                {" "}Будет создана тема в чате ЭРА.
              </p>
            </>
          ) : (
            <>
              <p style={{ marginTop: 0, color: "var(--era-text-muted)" }}>
                {mode === "edit"
                  ? "Те же поля, что при создании. Изменения сохраняются без лишних шагов."
                  : "Текст, дата, место и фото. Черновик сохраняется автоматически."}
              </p>
              <Field label="Текст анонса">
                <textarea
                  required
                  value={draft.full_description}
                  onChange={(event) => updateText(event.target.value)}
                  rows={8}
                  maxLength={10000}
                  placeholder="Вставьте текст мероприятия целиком…"
                />
              </Field>
              <Field label="Заголовок">
                <input
                  required
                  value={draft.title === "Новое мероприятие" ? "" : draft.title}
                  onChange={(event) => onChange((current) => ({ ...current, title: event.target.value }))}
                  maxLength={255}
                  placeholder="Первая строка текста или свой заголовок"
                />
              </Field>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 10rem), 1fr))", gap: "0.5rem" }}>
                <Field label="Дата">
                  <input
                    required
                    type="date"
                    style={{ width: "100%", minWidth: 0, boxSizing: "border-box" }}
                    value={draft.event_date}
                    onChange={(event) => onChange((current) => ({ ...current, event_date: event.target.value }))}
                  />
                </Field>
                <Field label="Время">
                  <input
                    required
                    type="time"
                    style={{ width: "100%", minWidth: 0, boxSizing: "border-box" }}
                    value={draft.event_time.slice(0, 5)}
                    onChange={(event) => onChange((current) => ({ ...current, event_time: event.target.value }))}
                  />
                </Field>
              </div>
              <Field label="Место или ссылка">
                <input
                  required
                  value={draft.location}
                  maxLength={255}
                  onChange={(event) => onChange((current) => ({ ...current, location: event.target.value }))}
                  placeholder="Адрес или ссылка на онлайн-встречу"
                />
              </Field>
              <Field label="Ссылка для внешней записи (необязательно)">
                <input
                  type="url"
                  maxLength={500}
                  placeholder="https://t.me/..."
                  value={draft.registration_url ?? ""}
                  onChange={(event) => onChange((current) => ({
                    ...current,
                    registration_url: event.target.value,
                    registration_required: event.target.value ? false : current.registration_required,
                  }))}
                />
              </Field>
              <Field label="Фото (до 5 МБ)">
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    if (file) void poster(file);
                    event.target.value = "";
                  }}
                />
              </Field>
              {draft.has_poster && (
                <div style={{ marginBottom: "0.8rem" }}>
                  {posterUrl && (
                    <img alt="Прикреплённая афиша" src={posterUrl} style={{ width: "100%", maxHeight: 200, objectFit: "contain", borderRadius: "0.8rem" }} />
                  )}
                  <button type="button" onClick={() => void poster(null)}>Удалить фото</button>
                </div>
              )}

              <details open={mode === "edit" ? undefined : undefined}>
                <summary>Ещё</summary>
                <label>
                  <input
                    type="checkbox"
                    checked={draft.issue_certificate !== false}
                    onChange={(event) => onChange((current) => ({ ...current, issue_certificate: event.target.checked }))}
                  />
                  {" "}Сертификат участника с подписью и печатью
                </label>
                <Field label="Анонс">
                  <select
                    value={draft.broadcast_enabled ? draft.broadcast_targets[0] : "general"}
                    onChange={(event) => {
                      const choice = event.target.value;
                      onChange((current) => ({
                        ...current,
                        broadcast_enabled: choice !== "general",
                        broadcast_targets: [choice],
                      }));
                    }}
                  >
                    <option value="general">Общий чат</option>
                    <option value="bot">В личные сообщения участников</option>
                    <option value="bot_and_chat">Общий чат и личные сообщения</option>
                  </select>
                </Field>
                <p>Напомнить зарегистрированным</p>
                {[1440, 180, 60].map((minutes) => (
                  <label key={minutes}>
                    <input
                      type="checkbox"
                      checked={draft.reminders.includes(minutes)}
                      onChange={(event) => onChange((current) => ({
                        ...current,
                        reminders: event.target.checked
                          ? [...current.reminders, minutes]
                          : current.reminders.filter((value) => value !== minutes),
                      }))}
                    />
                    {" "}За {minutes / 60} ч{" "}
                  </label>
                ))}
                <Field label="Формат">
                  <select
                    value={draft.attendance_mode}
                    onChange={(event) => onChange((current) => ({
                      ...current,
                      attendance_mode: event.target.value as AdminEventDraft["attendance_mode"],
                    }))}
                  >
                    <option value="offline">Офлайн</option>
                    <option value="online">Онлайн</option>
                    <option value="hybrid">Гибрид</option>
                  </select>
                </Field>
                <Field label="Окончание">
                  <input
                    type="time"
                    style={{ width: "100%", minWidth: 0, boxSizing: "border-box" }}
                    value={draft.end_time ?? ""}
                    onChange={(event) => onChange((current) => ({ ...current, end_time: event.target.value || null }))}
                  />
                </Field>
                <Field label="Адрес">
                  <input
                    value={draft.address ?? ""}
                    onChange={(event) => onChange((current) => ({ ...current, address: event.target.value }))}
                    placeholder="Улица, дом — если нужно"
                  />
                </Field>
                <label>
                  <input
                    type="checkbox"
                    checked={draft.registration_required}
                    disabled={Boolean(draft.registration_url)}
                    onChange={(event) => onChange((current) => ({ ...current, registration_required: event.target.checked }))}
                  />
                  {" "}Регистрация внутри ЭРА
                </label>
                {draft.registration_required && (
                  <Field label="Количество мест">
                    <input
                      type="number"
                      min={1}
                      max={5000}
                      value={draft.participant_limit ?? ""}
                      onChange={(event) => onChange((current) => ({
                        ...current,
                        participant_limit: event.target.value ? Number(event.target.value) : null,
                      }))}
                      placeholder="Без ограничения"
                    />
                  </Field>
                )}
                <Field label="Баллы за посещение">
                  <input
                    type="number"
                    min={0}
                    max={200}
                    value={draft.points_for_visit}
                    onChange={(event) => onChange((current) => ({ ...current, points_for_visit: Number(event.target.value) }))}
                  />
                </Field>
                <Field label="Ссылка на чат мероприятия">
                  <input
                    type="url"
                    value={draft.chat_url ?? ""}
                    onChange={(event) => onChange((current) => ({ ...current, chat_url: event.target.value || null }))}
                    placeholder="https://t.me/+..."
                  />
                </Field>
                {mode === "edit" && (
                  <>
                    <Field label="Автоматически закрыть тему (Ереван)">
                      <input
                        type="datetime-local"
                        name="topic_close_at"
                        style={{ width: "100%", boxSizing: "border-box" }}
                        value={yerevanInputTime(draft.topic_close_at)}
                        disabled={draft.topic_close_state === "closed"}
                        onChange={(event) => onChange((current) => ({ ...current, topic_close_at: event.target.value || null }))}
                      />
                    </Field>
                    <p style={{ margin: "0 0 0.5rem", fontSize: "0.82rem", color: "var(--era-text-muted)" }}>
                      {draft.topic_close_state === "closed"
                        ? "Тема закрыта: сообщения сохранены."
                        : draft.topic_close_state === "attention"
                          ? "Тема требует проверки организатора."
                          : "Тема открыта."}
                    </p>
                    {onTopicAction && onTopicConfirmChange && (
                      draft.topic_close_state === "closed" ? (
                        <button type="button" onClick={() => onTopicConfirmChange("reopen")}>↪ Переоткрыть тему</button>
                      ) : (
                        <button type="button" onClick={() => onTopicConfirmChange("close")}>Закрыть тему сейчас</button>
                      )
                    )}
                    {topicConfirm && onTopicAction && onTopicConfirmChange && (
                      <div role="group" aria-label="Подтвердить действие с темой" style={{ display: "grid", gap: "0.45rem", marginTop: "0.5rem" }}>
                        <small>
                          {topicConfirm === "close"
                            ? "Закрыть обсуждение? История сохранится."
                            : "Снова разрешить сообщения? Дата автоматического закрытия будет очищена."}
                        </small>
                        <button type="button" className="era-btn-primary" onClick={() => void onTopicAction(topicConfirm)}>Подтвердить</button>
                        <button type="button" onClick={() => onTopicConfirmChange(null)}>Отмена</button>
                      </div>
                    )}
                  </>
                )}
                {onOpenWizard && mode === "create" && (
                  <button type="button" disabled={busy || saving} onClick={onOpenWizard} style={{ marginTop: "0.7rem" }}>
                    Открыть подробный конструктор
                  </button>
                )}
              </details>
            </>
          )}
        </fieldset>

        <p aria-live="polite" style={{ fontSize: "0.8rem", color: "var(--era-text-muted)" }}>
          {saving ? "Сохраняем…" : saveLabel}
        </p>
        {(photoError || error) && <p role="alert" style={{ color: "var(--era-error)" }}>{photoError || error}</p>}

        <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
          {preview && (
            <button type="button" disabled={busy} onClick={() => setPreview(false)}>Изменить</button>
          )}
          {mode === "create" ? (
            preview ? (
              <button type="submit" className="era-btn-primary" disabled={busy || saving || !valid}>
                {busy ? "Публикуем…" : "Опубликовать"}
              </button>
            ) : (
              <button type="submit" className="era-btn-primary" disabled={busy || !valid || Boolean(photoError)}>
                Проверить и опубликовать
              </button>
            )
          ) : (
            <button type="submit" className="era-btn-primary" disabled={busy || saving || !valid || Boolean(photoError)}>
              {busy ? "Сохраняем…" : "Сохранить"}
            </button>
          )}
        </div>
      </form>
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label style={{ display: "flex", flexDirection: "column", gap: "0.3rem", marginBottom: "0.8rem", minWidth: 0 }}>
      <strong>{label}</strong>
      {children}
    </label>
  );
}
