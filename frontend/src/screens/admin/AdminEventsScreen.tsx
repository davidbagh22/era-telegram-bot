import { useState } from "react";
import { ActionCell } from "../../components/ActionCell";
import { AdminBackButton, AdminGroup, AdminSectionHeader } from "../../components/AdminSection";
import { AdminRecentRegistrations } from "./AdminRecentRegistrations";
import { ActivitySubmissionsPanel } from "./events/ActivitySubmissionsPanel";
import { AdminEventCreatePanel } from "./events/AdminEventCreatePanel";
import { EventActivitiesPanel } from "./events/EventActivitiesPanel";
import { EventCertificatesPanel } from "./events/EventCertificatesPanel";
import { EventModerationPanel } from "./events/EventModerationPanel";
import { EventParticipantsPanel } from "./events/EventParticipantsPanel";
import { EventsList } from "./events/EventsList";

type EventsSection = "create" | "moderation" | "operations" | "activities" | "more" | "certificates";
type ActivitiesMode = "review" | "manage";

interface AdminEventsScreenProps {
  initialEventId?: number | null;
  /** Deep-link from «Нужно внимание» into a concrete resolver, not the hub. */
  initialSection?: EventsSection | null;
  initialActivitiesMode?: ActivitiesMode | null;
  onMessageRegistrants?: (eventId: number, title: string) => void;
  onOpenAttendanceProofs?: (eventId?: number) => void;
  onOpenPortfolio?: () => void;
}

export function AdminEventsScreen({
  initialEventId = null,
  initialSection = null,
  initialActivitiesMode = null,
  onMessageRegistrants,
  onOpenAttendanceProofs,
  onOpenPortfolio,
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
  const [certificateEventId, setCertificateEventId] = useState<number | null>(null);

  const backToList = () => {
    setSection("operations");
    setSelectedEventId(null);
    setFocusParticipants(false);
    setActivitiesMode(null);
    setCertificateEventId(null);
    if (initialEventId) window.location.hash = "#/admin";
  };

  if (section === "certificates" && certificateEventId !== null) {
    return (
      <EventCertificatesPanel
        eventId={certificateEventId}
        onBack={() => {
          setSection("operations");
          setSelectedEventId(certificateEventId);
          setCertificateEventId(null);
        }}
      />
    );
  }

  if (section === "create") {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        <AdminBackButton label="К событиям" onClick={backToList} />
        <AdminSectionHeader
          title="Создать мероприятие"
          description="Текст, дата, место и фото на одном экране. После публикации управляйте карточкой события."
        />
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
    const managingOneEvent = activitiesMode === "manage" && selectedEventId !== null;
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        {!managingOneEvent && (
          <AdminBackButton label="К событиям" onClick={backToList} />
        )}
        <AdminSectionHeader
          title="Активности после события"
          description={
            managingOneEvent
              ? "Задания и материалы именно для выбранного мероприятия."
              : "Задания, материалы и результаты участников."
          }
        />
        {activitiesMode === null && (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <ActionCell title="Проверить результаты" description="Что участники уже отправили после мероприятий" leading="✓" onClick={() => setActivitiesMode("review")} />
            <ActionCell title="Создать активности" description="Выбрать мероприятие и добавить задания участникам" leading="＋" onClick={() => setActivitiesMode("manage")} />
          </div>
        )}
        {activitiesMode === "review" && (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <AdminBackButton label="Назад" onClick={() => setActivitiesMode(null)} />
            <ActivitySubmissionsPanel eventId={selectedEventId} />
          </div>
        )}
        {activitiesMode === "manage" && selectedEventId === null && (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <AdminBackButton label="Назад" onClick={() => setActivitiesMode(null)} />
            <EventsList onSelect={setSelectedEventId} />
          </div>
        )}
        {managingOneEvent && (
          <EventActivitiesPanel
            eventId={selectedEventId}
            backLabel={initialSection === "activities" ? "← К выбору мероприятия" : "← К мероприятию"}
            onBack={() => {
              if (initialSection === "activities") {
                setSelectedEventId(null);
                return;
              }
              setSection("operations");
              setActivitiesMode(null);
            }}
          />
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
            <ActionCell title="Фото-подтверждения участия" description="Общая очередь селфи по всем мероприятиям" leading="▣" onClick={() => onOpenAttendanceProofs()} />
          )}
          {onOpenPortfolio && (
            <ActionCell
              title="Письма и портфолио"
              description="Проверка достижений и официальных рекомендательных писем — не выдача PDF за мероприятие"
              leading="★"
              onClick={onOpenPortfolio}
            />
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
        onOpenCertificates={(eventId) => {
          setCertificateEventId(eventId);
          setSection("certificates");
        }}
        onOpenActivities={(eventId) => {
          setSelectedEventId(eventId);
          setActivitiesMode("manage");
          setSection("activities");
        }}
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
      <AdminSectionHeader title="События" description="Список мероприятий и создание на одном экране. Тап по событию — управление.">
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
