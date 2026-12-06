import { useState } from "react";
import { ActionCell } from "../../components/ActionCell";
import { AdminBackButton, AdminGroup, AdminSectionHeader } from "../../components/AdminSection";
import { AdminRecentRegistrations } from "./AdminRecentRegistrations";
import { ActivitySubmissionsPanel } from "./events/ActivitySubmissionsPanel";
import { AdminEventCreatePanel } from "./events/AdminEventCreatePanel";
import { EventActivitiesPanel } from "./events/EventActivitiesPanel";
import { EventModerationPanel } from "./events/EventModerationPanel";
import { EventParticipantsPanel } from "./events/EventParticipantsPanel";
import { EventsList } from "./events/EventsList";

type EventsSection = "create" | "moderation" | "operations" | "activities" | "more";
type ActivitiesMode = "review" | "manage";

interface AdminEventsScreenProps {
  initialEventId?: number | null;
  /** Deep-link from «Нужно внимание» into a concrete resolver, not the hub. */
  initialSection?: EventsSection | null;
  initialActivitiesMode?: ActivitiesMode | null;
  onMessageRegistrants?: (eventId: number, title: string) => void;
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
  // Hub opens on the event list; create / moderation / activities are explicit launches.
  const [section, setSection] = useState<EventsSection>(
    initialEventId ? "operations" : initialSection ?? "operations",
  );
  const [selectedEventId, setSelectedEventId] = useState<number | null>(initialEventId);
  const [focusParticipants, setFocusParticipants] = useState(false);
  const [activitiesMode, setActivitiesMode] = useState<ActivitiesMode | null>(
    initialSection === "activities" ? initialActivitiesMode : null,
  );

  const backToList = () => {
    setSection("operations");
    setSelectedEventId(null);
    setFocusParticipants(false);
    setActivitiesMode(null);
    if (initialEventId) window.location.hash = "#/admin";
  };

  if (section === "create") {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        <AdminBackButton label="К событиям" onClick={backToList} />
        <AdminSectionHeader title="Создать мероприятие" description="Текст, дата, место и фото на одном экране." />
        <AdminEventCreatePanel />
      </div>
    );
  }

  if (section === "moderation") {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        <AdminBackButton label="К событиям" onClick={backToList} />
        <AdminSectionHeader title="На согласовании" description="Проверить предложения мероприятий от команды." />
        <EventModerationPanel />
      </div>
    );
  }

  if (section === "activities") {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        <AdminBackButton label="К событиям" onClick={backToList} />
        <AdminSectionHeader title="Активности после события" description="Задания, материалы и результаты участников." />
        {activitiesMode === null && (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <ActionCell title="Проверить результаты" description="Что участники уже отправили после мероприятий" leading="✓" onClick={() => setActivitiesMode("review")} />
            <ActionCell title="Создать активности" description="Выбрать мероприятие и добавить задания участникам" leading="＋" onClick={() => setActivitiesMode("manage")} />
          </div>
        )}
        {activitiesMode === "review" && (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <AdminBackButton label="Назад" onClick={() => setActivitiesMode(null)} />
            <ActivitySubmissionsPanel />
          </div>
        )}
        {activitiesMode === "manage" && selectedEventId === null && (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <AdminBackButton label="Назад" onClick={() => setActivitiesMode(null)} />
            <EventsList onSelect={setSelectedEventId} />
          </div>
        )}
        {activitiesMode === "manage" && selectedEventId !== null && (
          <EventActivitiesPanel eventId={selectedEventId} onBack={() => setSelectedEventId(null)} />
        )}
      </div>
    );
  }

  if (section === "more") {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        <AdminBackButton label="К событиям" onClick={backToList} />
        <AdminSectionHeader title="Ещё по событиям" description="Согласование, итоги и редкие инструменты." />
        <AdminGroup title="Согласование и итоги">
          <ActionCell title="На согласовании" description="Проверить предложения мероприятий от команды" leading="✓" onClick={() => setSection("moderation")} />
          <ActionCell title="Активности после события" description="Задания, материалы и результаты участников" leading="✦" onClick={() => { setActivitiesMode(null); setSection("activities"); }} />
          {onOpenAttendanceProofs && (
            <ActionCell title="Фото-подтверждения участия" description="Проверка селфи и подтверждение посещаемости" leading="▣" onClick={onOpenAttendanceProofs} />
          )}
          {onOpenCertificates && (
            <ActionCell title="Сертификаты и портфолио" description="Проверка достижений и официальных рекомендательных писем" leading="★" onClick={onOpenCertificates} />
          )}
        </AdminGroup>
        <AdminRecentRegistrations onOpen={() => setSection("operations")} />
      </div>
    );
  }

  // Default hub: list + create.
  if (selectedEventId !== null) {
    return (
      <EventParticipantsPanel
        eventId={selectedEventId}
        focusParticipants={focusParticipants}
        onMessageRegistrants={onMessageRegistrants}
        onOpenAttendanceProofs={onOpenAttendanceProofs}
        onOpenCertificates={onOpenCertificates}
        onOpenActivities={() => { setSelectedEventId(null); setActivitiesMode(null); setSection("activities"); }}
        onBack={() => {
          setSelectedEventId(null);
          setFocusParticipants(false);
          if (initialEventId) window.location.hash = "#/admin";
        }}
      />
    );
  }

  return (
    <div className="era-admin-hub">
      <AdminSectionHeader title="События" description="Список мероприятий и создание на одном экране.">
        <button type="button" className="era-btn-primary" onClick={() => setSection("create")}>＋ Создать</button>
        <button type="button" onClick={() => setSection("more")}>Ещё</button>
      </AdminSectionHeader>
      <EventsList
        onSelect={(eventId) => { setFocusParticipants(false); setSelectedEventId(eventId); }}
        onMessageRegistrants={onMessageRegistrants}
        canRemove
      />
      <AdminRecentRegistrations onOpen={() => undefined} />
    </div>
  );
}
