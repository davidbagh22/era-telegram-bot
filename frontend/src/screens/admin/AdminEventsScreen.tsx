import { useState } from "react";
import { ActionCell } from "../../components/ActionCell";
import { AdminBackButton, AdminGroup, AdminSectionHeader, AdminSubHeader } from "../../components/AdminSection";
import { AdminRecentRegistrations } from "./AdminRecentRegistrations";
import { ActivitySubmissionsPanel } from "./events/ActivitySubmissionsPanel";
import { AdminEventCreatePanel } from "./events/AdminEventCreatePanel";
import { EventActivitiesPanel } from "./events/EventActivitiesPanel";
import { EventModerationPanel } from "./events/EventModerationPanel";
import { EventParticipantsPanel } from "./events/EventParticipantsPanel";
import { EventPosterEditor } from "./events/EventPosterEditor";
import { EventsList } from "./events/EventsList";

type EventsSection = "create" | "moderation" | "operations" | "activities";
type ActivitiesMode = "review" | "manage";

const SECTIONS: { value: EventsSection; label: string; description: string; icon: string }[] = [
  { value: "create", label: "Создать мероприятие", description: "Черновик или сразу открыть регистрацию", icon: "＋" },
  { value: "operations", label: "Мероприятия и участники", description: "Карточка, афиша, регистрации, посещаемость и удаление", icon: "◎" },
  { value: "moderation", label: "На согласовании", description: "Проверить предложения мероприятий от команды", icon: "✓" },
  { value: "activities", label: "Активности после события", description: "Задания, материалы и результаты участников", icon: "✦" },
];

interface AdminEventsScreenProps {
  initialEventId?: number | null;
  /** Deep-link from «Нужно внимание» into a concrete resolver, not the menu. */
  initialSection?: EventsSection | null;
  initialActivitiesMode?: ActivitiesMode | null;
  onMessageRegistrants?: (eventId: number, title: string) => void;
  /** Section-hub entries that live in other admin screens but belong to events. */
  onOpenAttendanceProofs?: () => void;
  onOpenCertificates?: () => void;
}

export function AdminEventsScreen({
  initialEventId = null,
  initialSection = null,
  initialActivitiesMode = null,
  onMessageRegistrants,
  onOpenAttendanceProofs,
  onOpenCertificates,
}: AdminEventsScreenProps) {
  const [section, setSection] = useState<EventsSection | null>(
    initialEventId ? "operations" : initialSection,
  );
  const [selectedEventId, setSelectedEventId] = useState<number | null>(initialEventId);
  const [focusParticipants, setFocusParticipants] = useState(false);
  const [posterEventId, setPosterEventId] = useState<number | null>(null);
  const [activitiesMode, setActivitiesMode] = useState<ActivitiesMode | null>(
    initialSection === "activities" ? initialActivitiesMode : null,
  );

  const backToMenu = () => {
    setSection(null);
    setSelectedEventId(null);
    setPosterEventId(null);
    setFocusParticipants(false);
    setActivitiesMode(null);
    if (initialEventId) window.location.hash = "#/admin";
  };

  if (!section) {
    const open = (value: EventsSection) => () => setSection(value);
    const meta = (value: EventsSection) => SECTIONS.find((item) => item.value === value)!;
    return (
      <div className="era-admin-hub">
        <AdminSectionHeader title="События" description="Всё о мероприятиях: создание, участники, посещаемость и итоги.">
          <button type="button" className="era-btn-primary" onClick={open("create")}>＋ Создать мероприятие</button>
        </AdminSectionHeader>
        <AdminGroup title="Мероприятия">
          {(["operations", "moderation"] as const).map((value) => (
            <ActionCell key={value} title={meta(value).label} description={meta(value).description} leading={meta(value).icon} onClick={open(value)} />
          ))}
        </AdminGroup>
        <AdminGroup title="После события">
          <ActionCell title={meta("activities").label} description={meta("activities").description} leading={meta("activities").icon} onClick={open("activities")} />
          {onOpenAttendanceProofs && (
            <ActionCell title="Фото-подтверждения участия" description="Проверка селфи и подтверждение посещаемости" leading="▣" onClick={onOpenAttendanceProofs} />
          )}
          {onOpenCertificates && (
            <ActionCell title="Сертификаты и портфолио" description="Проверка достижений и официальных рекомендательных писем" leading="★" onClick={onOpenCertificates} />
          )}
        </AdminGroup>
        <AdminRecentRegistrations onOpen={open("operations")} />
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      <AdminBackButton label="К событиям" onClick={backToMenu} />
      <AdminSubHeader title={SECTIONS.find((item) => item.value === section)?.label ?? ""} description={SECTIONS.find((item) => item.value === section)?.description} />

      {section === "create" && <AdminEventCreatePanel />}
      {section === "moderation" && <EventModerationPanel />}
      {section === "operations" && (
        posterEventId !== null
          ? <EventPosterEditor eventId={posterEventId} onBack={() => setPosterEventId(null)} />
          : selectedEventId === null
            ? <EventsList
              onSelect={setSelectedEventId}
              onEditPoster={setPosterEventId}
              onOpenParticipants={(eventId) => { setFocusParticipants(true); setSelectedEventId(eventId); }}
              onMessageRegistrants={onMessageRegistrants}
              canRemove
            />
            : <EventParticipantsPanel eventId={selectedEventId} focusParticipants={focusParticipants} onBack={() => { setSelectedEventId(null); setFocusParticipants(false); if (initialEventId) window.location.hash = "#/admin"; }} />
      )}
      {section === "activities" && activitiesMode === null && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <ActionCell title="Проверить результаты" description="Что участники уже отправили после мероприятий" leading="✓" onClick={() => setActivitiesMode("review")} />
          <ActionCell title="Создать активности" description="Выбрать мероприятие и добавить задания участникам" leading="＋" onClick={() => setActivitiesMode("manage")} />
        </div>
      )}
      {section === "activities" && activitiesMode === "review" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <AdminBackButton label="Назад" onClick={() => setActivitiesMode(null)} />
          <ActivitySubmissionsPanel />
        </div>
      )}
      {section === "activities" && activitiesMode === "manage" && selectedEventId === null && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <AdminBackButton label="Назад" onClick={() => setActivitiesMode(null)} />
          <EventsList onSelect={setSelectedEventId} />
        </div>
      )}
      {section === "activities" && activitiesMode === "manage" && selectedEventId !== null && (
        <EventActivitiesPanel eventId={selectedEventId} onBack={() => setSelectedEventId(null)} />
      )}
    </div>
  );
}