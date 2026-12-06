import { useCallback, useEffect, useRef, useState } from "react";
import {
  changeEventTopic,
  fetchAdminEventPoster,
  fetchEventDraft,
  removeEventPoster,
  saveEventDraft,
  uploadEventPoster,
  type AdminEventDraft,
  type AdminEventDraftPatch,
} from "../../../api/adminEvents";
import { describeActionError } from "../../../api/client";
import { useAsync } from "../../../hooks/useAsync";
import { EventEditorForm } from "./EventEditorForm";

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

function patchFromEdit(draft: AdminEventDraft, baseline: AdminEventDraft): AdminEventDraftPatch {
  const patch: AdminEventDraftPatch = {};
  const assign = <K extends keyof AdminEventDraftPatch>(key: K, value: AdminEventDraftPatch[K], previous: unknown) => {
    if (value !== previous) patch[key] = value;
  };
  assign("title", draft.title, baseline.title);
  assign("full_description", draft.full_description, baseline.full_description);
  assign("short_description", draft.short_description, baseline.short_description);
  assign("event_date", draft.event_date, baseline.event_date);
  assign("event_time", draft.event_time.slice(0, 5), baseline.event_time.slice(0, 5));
  assign("end_time", draft.end_time ?? undefined, baseline.end_time);
  assign("location", draft.location, baseline.location);
  assign("address", draft.address ?? "", baseline.address ?? "");
  assign("attendance_mode", draft.attendance_mode, baseline.attendance_mode);
  assign("chat_url", draft.chat_url ?? "", baseline.chat_url ?? "");
  assign("registration_url", draft.registration_url ?? "", baseline.registration_url ?? "");
  assign("registration_required", draft.registration_required, baseline.registration_required);
  assign("participant_limit", draft.participant_limit, baseline.participant_limit);
  assign("points_for_visit", draft.points_for_visit, baseline.points_for_visit);
  assign("issue_certificate", draft.issue_certificate ?? null, baseline.issue_certificate ?? null);
  assign("broadcast_enabled", draft.broadcast_enabled, baseline.broadcast_enabled);
  if (draft.broadcast_targets.join(",") !== baseline.broadcast_targets.join(",")) {
    patch.broadcast_targets = draft.broadcast_targets;
  }
  if ([...draft.reminders].sort((a, b) => a - b).join(",") !== [...baseline.reminders].sort((a, b) => a - b).join(",")) {
    patch.reminders = draft.reminders;
  }
  if (yerevanInputTime(draft.topic_close_at) !== yerevanInputTime(baseline.topic_close_at)) {
    patch.topic_close_at = draft.topic_close_at ? yerevanInputTime(draft.topic_close_at) || null : null;
  }
  return patch;
}

/** Edit uses the same one-screen form as create. */
export function EventDetailsEditor({
  eventId,
  onClose,
  onMessageRegistrants,
}: {
  eventId: number;
  onClose: () => void;
  onMessageRegistrants?: (eventId: number, title: string) => void;
}) {
  const [revision, setRevision] = useState(0);
  const state = useAsync(() => fetchEventDraft(eventId), [eventId, revision]);
  const [draft, setDraft] = useState<AdminEventDraft | null>(null);
  const baselineRef = useRef<AdminEventDraft | null>(null);
  const [posterUrl, setPosterUrl] = useState<string | null>(null);
  const [posterRevision, setPosterRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveLabel, setSaveLabel] = useState("Изменения сохраняются по кнопке «Сохранить»");
  const [error, setError] = useState<string | null>(null);
  const [rescheduledNotice, setRescheduledNotice] = useState<string | null>(null);
  const [topicConfirm, setTopicConfirm] = useState<"close" | "reopen" | null>(null);

  useEffect(() => {
    if (state.status === "ready") {
      baselineRef.current = state.data;
      setDraft(state.data);
    }
  }, [state]);

  useEffect(() => {
    setPosterUrl(null);
    if (!draft?.has_poster) return;
    let active = true;
    let objectUrl: string | null = null;
    void fetchAdminEventPoster(draft.id)
      .then((blob) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setPosterUrl(objectUrl);
      })
      .catch(() => {
        if (active) setPosterUrl(null);
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [draft?.id, draft?.has_poster, posterRevision]);

  const mutate = useCallback((recipe: (current: AdminEventDraft) => AdminEventDraft) => {
    setDraft((current) => (current ? recipe(current) : current));
    setSaveLabel("Есть несохранённые изменения");
  }, []);

  const changePoster = async (file: File | null) => {
    if (!draft || busy) return;
    setBusy(true);
    setError(null);
    try {
      const result = file ? await uploadEventPoster(draft.id, file) : await removeEventPoster(draft.id);
      setDraft((current) => (current ? { ...current, has_poster: result.has_poster } : current));
      setPosterRevision((value) => value + 1);
      setSaveLabel("Афиша обновлена ✓");
    } catch (reason) {
      setError(describeActionError(reason));
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    if (!draft || !baselineRef.current || busy) return;
    const patch = patchFromEdit(draft, baselineRef.current);
    if (!Object.keys(patch).length) {
      onClose();
      return;
    }
    const dateChanged = Boolean(patch.event_date || patch.event_time);
    setBusy(true);
    setSaving(true);
    setError(null);
    try {
      const saved = await saveEventDraft(eventId, patch);
      baselineRef.current = saved;
      setDraft(saved);
      setSaveLabel("Сохранено ✓");
      if (dateChanged && onMessageRegistrants) {
        setRescheduledNotice(
          `Дата/время обновлены (${patch.event_date ?? draft.event_date} ${(patch.event_time ?? draft.event_time).slice(0, 5)}). Напоминания пересчитаны.`,
        );
      } else {
        onClose();
      }
    } catch (reason) {
      setError(describeActionError(reason));
    } finally {
      setBusy(false);
      setSaving(false);
    }
  };

  const actOnTopic = async (action: "close" | "reopen") => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await changeEventTopic(eventId, action);
      setTopicConfirm(null);
      setRevision((value) => value + 1);
    } catch (reason) {
      setError(describeActionError(reason));
    } finally {
      setBusy(false);
    }
  };

  if (state.status === "loading" || !draft) return <p>Открываем карточку…</p>;
  if (state.status === "error") {
    return (
      <p>
        Карточка недоступна.{" "}
        <button type="button" onClick={() => setRevision(revision + 1)}>Повторить</button>{" "}
        <button type="button" onClick={onClose}>Назад</button>
      </p>
    );
  }

  if (rescheduledNotice) {
    return (
      <div style={{ display: "grid", gap: 12, padding: 16 }}>
        <strong>Мероприятие перенесено</strong>
        <p style={{ margin: 0 }}>{rescheduledNotice}</p>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {onMessageRegistrants && (
            <button type="button" className="era-btn-primary" onClick={() => onMessageRegistrants(eventId, draft.title)}>
              Сообщить зарегистрированным
            </button>
          )}
          <button type="button" onClick={onClose}>Готово</button>
        </div>
      </div>
    );
  }

  return (
    <EventEditorForm
      mode="edit"
      draft={draft}
      posterUrl={posterUrl}
      busy={busy}
      saving={saving}
      saveLabel={saveLabel}
      error={error}
      onChange={mutate}
      onClose={onClose}
      onSubmit={save}
      onPoster={changePoster}
      onTopicAction={actOnTopic}
      topicConfirm={topicConfirm}
      onTopicConfirmChange={setTopicConfirm}
    />
  );
}
