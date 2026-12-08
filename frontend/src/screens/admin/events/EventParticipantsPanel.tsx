import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  describeActionError,
  fetchEventParticipants,
  fetchOperationalEvents,
} from "../../../api/client";
import {
  cancelAdminEvent,
  downloadEventParticipants,
  fetchEventShareText,
  restoreAdminEvent,
  setEventPublicListing,
} from "../../../api/adminEvents";
import { downloadEventParticipantsExcel } from "../../../api/adminEnriched";
import { BottomSheet } from "../../../components/BottomSheet";
import { Card } from "../../../components/Card";
import { EmptyState } from "../../../components/EmptyState";
import { StatusBadge } from "../../../components/StatusBadge";
import { useAsync } from "../../../hooks/useAsync";
import { RegistrantMessagePanel } from "./RegistrantMessagePanel";
import { EventDetailsEditor } from "./EventDetailsEditor";
import { EventPosterEditor } from "./EventPosterEditor";
import { EventLifecyclePanel } from "./EventLifecyclePanel";
import { registrationStatusHelp, registrationStatusLabel } from "../registrationStatus";

const FILTERS = [
  { value: "all", label: "Все статусы" },
  { value: "active", label: "Записались / подтвердили приход" },
  { value: "attended", label: "Были" },
  { value: "cancelled", label: "Отказались" },
  { value: "no_show", label: "Не были" },
  { value: "waitlist", label: "Лист ожидания" },
] as const;

type FilterValue = typeof FILTERS[number]["value"];

const GROUP_CHIPS: { value: FilterValue; label: string }[] = [
  { value: "all", label: "Все" },
  { value: "active", label: "Записались" },
  { value: "waitlist", label: "Лист ожидания" },
  { value: "attended", label: "Были" },
];

interface EventParticipantsPanelProps {
  eventId: number;
  onBack: () => void;
  focusParticipants?: boolean;
  onMessageRegistrants?: (eventId: number, title: string) => void;
  onOpenAttendanceProofs?: (eventId: number) => void;
  onOpenCertificates?: (eventId: number) => void;
  onOpenActivities?: (eventId: number) => void;
}

function formatRegisteredAt(value?: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function matchesFilter(status: string, filter: FilterValue): boolean {
  if (filter === "all") return true;
  if (filter === "active") return ["registered", "will_come"].includes(status);
  if (filter === "cancelled") return ["not_coming", "cancelled"].includes(status);
  return status === filter;
}

/** One tap from the list → one management page with clear blocks. */
export function EventParticipantsPanel({
  eventId,
  onBack,
  focusParticipants = false,
  onMessageRegistrants,
  onOpenAttendanceProofs,
  onOpenCertificates,
  onOpenActivities,
}: EventParticipantsPanelProps) {
  const [refreshKey, setRefreshKey] = useState(0);
  const state = useAsync(() => fetchEventParticipants(eventId), [eventId, refreshKey]);
  const meta = useAsync(async () => {
    const events = await fetchOperationalEvents();
    return events.find((item) => item.id === eventId) ?? null;
  }, [eventId, refreshKey]);
  const [exporting, setExporting] = useState<"xlsx" | "csv" | "excel" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [block, setBlock] = useState<"data" | "poster" | null>(null);
  const [shareBusy, setShareBusy] = useState(false);
  const [shareText, setShareText] = useState<string | null>(null);
  const [shareStatus, setShareStatus] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<FilterValue>("all");
  const [busyListing, setBusyListing] = useState(false);
  const [listedOverride, setListedOverride] = useState<boolean | null>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [busyRemove, setBusyRemove] = useState(false);
  const [removed, setRemoved] = useState(false);

  const listRef = useRef<HTMLDivElement | null>(null);
  const refresh = useCallback(() => setRefreshKey((key) => key + 1), []);
  useEffect(() => {
    if (focusParticipants && state.status === "ready") listRef.current?.scrollIntoView?.({ block: "start" });
  }, [focusParticipants, state.status]);

  const handleExport = async (format: "xlsx" | "csv") => {
    setExporting(format);
    setActionError(null);
    try {
      await downloadEventParticipants(eventId, format);
    } catch (error) {
      setActionError(describeActionError(error));
    } finally {
      setExporting(null);
    }
  };

  const handleExcel = async () => {
    setExporting("excel");
    setActionError(null);
    try {
      const blob = await downloadEventParticipantsExcel(eventId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `ERA_event_${eventId}_participants.xlsx`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      setActionError(describeActionError(error));
    } finally {
      setExporting(null);
    }
  };

  const copyAnnouncement = async () => {
    setShareBusy(true);
    setShareStatus("");
    try {
      const { text } = await fetchEventShareText(eventId);
      setShareText(text);
      if (!navigator.clipboard?.writeText) {
        setShareStatus("Выделите текст ниже и скопируйте вручную.");
        return;
      }
      try {
        await navigator.clipboard.writeText(text);
        setShareStatus("Анонс со ссылками скопирован.");
      } catch {
        setShareStatus("Автокопирование недоступно. Выделите текст ниже.");
      }
    } catch (error) {
      setShareStatus(describeActionError(error));
    } finally {
      setShareBusy(false);
    }
  };

  const isListed = listedOverride ?? (meta.status === "ready" ? meta.data?.show_in_public_listing !== false : true);

  const toggleListing = async () => {
    if (busyListing) return;
    setBusyListing(true);
    setActionError(null);
    try {
      const updated = await setEventPublicListing(eventId, !isListed);
      setListedOverride(updated.show_in_public_listing);
    } catch (error) {
      setActionError(describeActionError(error));
    } finally {
      setBusyListing(false);
    }
  };

  const removeEvent = async () => {
    if (busyRemove) return;
    setBusyRemove(true);
    setActionError(null);
    try {
      await cancelAdminEvent(eventId);
      setConfirmRemove(false);
      setRemoved(true);
    } catch (error) {
      setActionError(describeActionError(error));
      setConfirmRemove(false);
    } finally {
      setBusyRemove(false);
    }
  };

  const undoRemove = async () => {
    if (busyRemove) return;
    setBusyRemove(true);
    setActionError(null);
    try {
      await restoreAdminEvent(eventId);
      setRemoved(false);
      refresh();
    } catch (error) {
      setActionError(describeActionError(error));
    } finally {
      setBusyRemove(false);
    }
  };

  const participants = state.status === "ready" ? state.data : [];
  const stats = useMemo(() => ({
    registrations: participants.filter((item) => ["registered", "will_come", "attended"].includes(item.status)).length,
    attended: participants.filter((item) => item.status === "attended").length,
    cancelled: participants.filter((item) => ["not_coming", "cancelled"].includes(item.status)).length,
    noShow: participants.filter((item) => item.status === "no_show").length,
    waitlist: participants.filter((item) => item.status === "waitlist").length,
  }), [participants]);

  const filtered = useMemo(() => {
    const normalized = query.trim().toLocaleLowerCase("ru");
    return participants
      .filter((item) => {
        if (!matchesFilter(item.status, filter)) return false;
        return !normalized || item.participant_name.toLocaleLowerCase("ru").includes(normalized);
      })
      .sort((left, right) => {
        const byTime = Date.parse(right.registered_at ?? "") - Date.parse(left.registered_at ?? "");
        return Number.isNaN(byTime) || byTime === 0 ? right.registration_id - left.registration_id : byTime;
      });
  }, [filter, participants, query]);

  const chipCounts = useMemo(
    () => Object.fromEntries(GROUP_CHIPS.map((chip) => [chip.value, participants.filter((item) => matchesFilter(item.status, chip.value)).length])),
    [participants],
  );

  const title = meta.status === "ready" ? meta.data?.title ?? "Мероприятие" : "Мероприятие";
  const eventStatus = meta.status === "ready" ? meta.data?.status ?? "" : "";
  const past = ["completed", "report_submitted"].includes(eventStatus);

  if (block === "data") {
    return (
      <EventDetailsEditor
        eventId={eventId}
        onClose={() => { setBlock(null); refresh(); }}
        onMessageRegistrants={onMessageRegistrants}
      />
    );
  }
  if (block === "poster") {
    return <EventPosterEditor eventId={eventId} onBack={() => { setBlock(null); refresh(); }} />;
  }

  if (removed) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        <Card data-testid="event-remove-undo-banner">
          <strong>Мероприятие убрано</strong>
          <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-muted)" }}>{title} · записано в аудит</p>
          <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.75rem" }}>
            <button type="button" disabled={busyRemove} onClick={() => void undoRemove()}>
              {busyRemove ? "Возвращаем…" : "Вернуть"}
            </button>
            <button type="button" className="era-btn-primary" onClick={onBack}>К списку</button>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      <button type="button" onClick={onBack} style={{ alignSelf: "flex-start" }}>← К мероприятиям</button>
      <h1 style={{ margin: 0, fontSize: "1.35rem" }}>{title}</h1>
      <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "0.875rem" }}>
        Одна страница управления: данные, афиша, участники и итоги.
      </p>

      {actionError && <p role="alert" style={{ color: "var(--era-error)", fontSize: "0.8125rem", margin: 0 }}>{actionError}</p>}

      <Card>
        <strong>Данные</strong>
        <p style={{ margin: "0.35rem 0 0.75rem", color: "var(--era-text-muted)", fontSize: "0.82rem" }}>
          Тот же экран, что при создании: текст, дата, место и настройки.
        </p>
        <button type="button" className="era-btn-primary" onClick={() => setBlock("data")}>Открыть данные</button>
      </Card>

      <Card>
        <strong>Афиша</strong>
        <p style={{ margin: "0.35rem 0 0.75rem", color: "var(--era-text-muted)", fontSize: "0.82rem" }}>
          Главное фото карточки и страницы события.
        </p>
        <button type="button" onClick={() => setBlock("poster")}>Изменить афишу</button>
      </Card>

      <Card>
        <strong>Участники</strong>
        <p style={{ margin: "0.35rem 0 0.75rem", color: "var(--era-text-muted)", fontSize: "0.82rem" }}>
          Регистрации, Excel, сообщение записанным и код присутствия.
        </p>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem" }}>
          <button type="button" disabled={exporting !== null} onClick={() => void handleExcel()}>
            {exporting === "excel" ? "Формируем Excel…" : "Скачать Excel"}
          </button>
          {onMessageRegistrants && (
            <button type="button" onClick={() => onMessageRegistrants(eventId, title)}>Написать участникам</button>
          )}
        </div>
        <div style={{ marginTop: "0.75rem" }}>
          <RegistrantMessagePanel key={eventId} eventId={eventId} />
        </div>
        <div style={{ marginTop: "0.75rem" }}>
          <EventLifecyclePanel eventId={eventId} onChanged={refresh} />
        </div>
      </Card>

      <Card>
        <strong>После события</strong>
        <p style={{ margin: "0.35rem 0 0.75rem", color: "var(--era-text-muted)", fontSize: "0.82rem" }}>
          {past
            ? "Шаги ниже открывают экраны именно этого мероприятия, не общий список."
            : "Когда мероприятие завершится, шаги откроют работу по этому событию."}
        </p>
        <ol style={{ margin: "0 0 0.75rem", paddingLeft: "1.2rem", color: "var(--era-text-secondary)", fontSize: "0.875rem", lineHeight: 1.5 }}>
          <li>Проверить явку в списке участников</li>
          <li>Фото-подтверждения этого события</li>
          <li>Выдать сертификаты участникам</li>
          <li>Активности этого события</li>
        </ol>
        <div style={{ display: "grid", gap: "0.5rem" }}>
          {onOpenCertificates && (
            <button
              type="button"
              className="era-btn-primary"
              onClick={() => onOpenCertificates(eventId)}
              data-testid="event-post-certificates"
            >
              Выдать сертификаты участникам
            </button>
          )}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem" }}>
            {onOpenAttendanceProofs && (
              <button type="button" onClick={() => onOpenAttendanceProofs(eventId)} data-testid="event-post-photos">
                Фото этого события
              </button>
            )}
            {onOpenActivities && (
              <button type="button" onClick={() => onOpenActivities(eventId)} data-testid="event-post-activities">
                Активности события
              </button>
            )}
          </div>
        </div>
      </Card>

      <Card>
        <strong>Поделиться</strong>
        <p style={{ margin: "0.3rem 0 0.7rem", color: "var(--era-text-muted)", fontSize: "0.82rem" }}>
          Актуальные дата, место, ссылка на тему и прямая регистрация. Ничего не отправляется автоматически.
        </p>
        <button type="button" onClick={() => void copyAnnouncement()} disabled={shareBusy}>
          {shareBusy ? "Подготавливаем…" : "Скопировать анонс"}
        </button>
        {shareStatus && <p role="status">{shareStatus}</p>}
        {shareText && (
          <textarea
            aria-label="Готовый анонс для копирования"
            readOnly
            value={shareText}
            rows={7}
            onFocus={(e) => e.currentTarget.select()}
            style={{ display: "block", width: "100%", boxSizing: "border-box", marginTop: "0.65rem" }}
          />
        )}
      </Card>

      <Card>
        <strong>Афиша и удаление</strong>
        <div style={{ display: "grid", gap: "0.5rem", marginTop: "0.75rem" }}>
          <button type="button" disabled={busyListing || meta.status !== "ready"} onClick={() => void toggleListing()}>
            {isListed ? "Скрыть из общей афиши" : "Вернуть в общую афишу"}
          </button>
          <button
            type="button"
            data-testid={`event-remove-${eventId}`}
            disabled={busyRemove}
            onClick={() => setConfirmRemove(true)}
            style={{ color: "var(--era-error, var(--era-red))", borderColor: "var(--era-error, var(--era-red))" }}
          >
            Убрать
          </button>
        </div>
      </Card>

      {state.status === "ready" && (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(2,minmax(0,1fr))", gap: ".5rem" }}>
          <Metric value={stats.registrations} label="Записались / придут / были" />
          <Metric value={stats.attended} label="Были" />
          <Metric value={stats.cancelled} label="Отказались" />
          <Metric value={stats.noShow} label="Не были" />
          {stats.waitlist > 0 && <Metric value={stats.waitlist} label="Лист ожидания" />}
        </div>
      )}

      <Card>
        <strong>Скачать список</strong>
        <p style={{ margin: ".3rem 0 .7rem", color: "var(--era-text-muted)", fontSize: ".82rem" }}>
          ФИО, телефон и организация из регистрационной формы. Доступно только организаторам.
        </p>
        <div style={{ display: "grid", gridTemplateColumns: "1.2fr .8fr", gap: ".5rem" }}>
          <button type="button" className="era-btn-primary" disabled={exporting !== null} onClick={() => void handleExport("xlsx")}>
            {exporting === "xlsx" ? "Готовим…" : "↓ XLSX"}
          </button>
          <button type="button" disabled={exporting !== null} onClick={() => void handleExport("csv")}>
            {exporting === "csv" ? "Готовим…" : "↓ CSV"}
          </button>
        </div>
      </Card>

      <div ref={listRef} style={{ scrollMarginTop: ".5rem" }}>
        <strong>Участники · {stats.registrations}</strong>
        <p style={{ margin: ".25rem 0 .5rem", color: "var(--era-text-muted)", fontSize: ".8rem" }}>
          Сначала новые записи. «Записался» ≠ «Подтвердил приход» ≠ «Был». Список Excel уходит владельцу в Telegram после каждой новой регистрации.
        </p>
        <details style={{ marginBottom: "0.5rem" }}>
          <summary style={{ cursor: "pointer", fontSize: "0.8125rem" }}>Что значат статусы</summary>
          <ul style={{ margin: "0.4rem 0 0", paddingLeft: "1.1rem", color: "var(--era-text-muted)", fontSize: "0.78rem", lineHeight: 1.45 }}>
            <li><strong>Записался</strong> — {registrationStatusHelp("registered")}</li>
            <li><strong>Подтвердил приход</strong> — {registrationStatusHelp("will_come")}</li>
            <li><strong>Был</strong> — {registrationStatusHelp("attended")}</li>
            <li><strong>Не был</strong> — {registrationStatusHelp("no_show")}</li>
            <li><strong>Лист ожидания</strong> — {registrationStatusHelp("waitlist")}</li>
          </ul>
        </details>
        <div
          role="group"
          aria-label="Группы участников"
          data-testid="participant-filter-chips"
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
            gap: "0.5rem",
          }}
        >
          {GROUP_CHIPS.map((chip) => (
            <button
              key={chip.value}
              type="button"
              aria-pressed={filter === chip.value}
              className={filter === chip.value ? "era-btn-primary" : undefined}
              onClick={() => setFilter(chip.value)}
              style={{
                width: "100%",
                minHeight: "2.5rem",
                padding: "0.45rem 0.625rem",
                fontSize: "0.8125rem",
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis",
              }}
            >
              {chip.label} · {chipCounts[chip.value] ?? 0}
            </button>
          ))}
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 180px), 1fr))", gap: ".5rem", minWidth: 0 }}>
        <input
          aria-label="Поиск участника"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Поиск участника"
          style={{ width: "100%", minWidth: 0, boxSizing: "border-box" }}
        />
        <select
          aria-label="Фильтр участников"
          value={filter}
          onChange={(event) => setFilter(event.target.value as FilterValue)}
          style={{ width: "100%", minWidth: 0, boxSizing: "border-box" }}
        >
          {FILTERS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
        </select>
      </div>

      {state.status === "loading" && <p style={{ color: "var(--era-text-muted)" }}>Загрузка участников…</p>}
      {state.status === "error" && (
        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-start", gap: ".75rem" }}>
          <EmptyState text="Не удалось загрузить участников." />
          <button type="button" onClick={refresh}>Повторить загрузку участников</button>
        </div>
      )}
      {state.status === "ready" && (
        <button type="button" onClick={refresh} style={{ alignSelf: "flex-start" }}>Обновить участников</button>
      )}
      {state.status === "ready" && participants.length === 0 && (
        <EmptyState text="Пока никто не зарегистрирован. Как только появится первая регистрация, участник будет здесь." />
      )}
      {state.status === "ready" && participants.length > 0 && filtered.length === 0 && (
        <EmptyState text="По этому поиску участников нет. Измените имя или фильтр." />
      )}

      {filtered.map((participant) => {
        const contactParts = [participant.organization, participant.phone]
          .map((part) => (part ?? "").trim())
          .filter(Boolean);
        const registeredLabel = formatRegisteredAt(participant.registered_at);
        return (
          <Card key={participant.registration_id} style={{ padding: "0.8rem 0.9rem" }}>
            <div data-testid={`participant-row-${participant.registration_id}`} style={{ display: "flex", flexDirection: "column", gap: "0.3rem", minWidth: 0 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "0.5rem", flexWrap: "wrap", minWidth: 0 }}>
                <strong style={{ flex: "1 1 8.5rem", minWidth: 0, lineHeight: 1.3, overflowWrap: "anywhere" }}>
                  {participant.participant_name}
                </strong>
                <StatusBadge
                  label={registrationStatusLabel(participant.status)}
                  tone={participant.status === "attended" ? "violet" : "neutral"}
                />
              </div>
              {contactParts.length > 0 && (
                <p style={{ margin: 0, color: "var(--era-text-secondary, var(--era-text-muted))", fontSize: "0.8125rem", lineHeight: 1.35, overflowWrap: "anywhere" }}>
                  {contactParts.join(" · ")}
                </p>
              )}
              <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "0.75rem" }}>
                {registrationStatusHelp(participant.status)}
                {registeredLabel ? ` · записан ${registeredLabel}` : ""}
              </p>
            </div>
          </Card>
        );
      })}

      <BottomSheet open={confirmRemove} onClose={() => { if (!busyRemove) setConfirmRemove(false); }} title="Убрать мероприятие?">
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <strong style={{ overflowWrap: "anywhere" }}>{title}</strong>
          <p data-testid="event-remove-registrations-note" style={{ margin: 0, fontSize: "0.875rem", fontWeight: 600 }}>
            {stats.registrations > 0
              ? past
                ? `Зарегистрировано участников: ${stats.registrations}. Мероприятие уже завершено, повторное уведомление об отмене не отправится.`
                : `Зарегистрировано участников: ${stats.registrations}. Им придёт уведомление «Мероприятие отменено».`
              : "Регистраций пока нет."}
          </p>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem" }}>
            <button type="button" disabled={busyRemove} onClick={() => setConfirmRemove(false)}>Отмена</button>
            <button type="button" className="era-btn-primary" disabled={busyRemove} onClick={() => void removeEvent()}>
              {busyRemove ? "Убираем…" : "Убрать мероприятие"}
            </button>
          </div>
        </div>
      </BottomSheet>
    </div>
  );
}

function Metric({ value, label }: { value: number; label: string }) {
  return (
    <Card style={{ padding: ".8rem" }}>
      <div style={{ fontSize: "1.6rem", fontWeight: 900 }}>{value}</div>
      <div style={{ color: "var(--era-text-muted)", fontSize: ".8rem" }}>{label}</div>
    </Card>
  );
}
