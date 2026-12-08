import { useState } from "react";
import { ActionCell } from "../../components/ActionCell";
import { AdminBackButton, AdminGroup, AdminSectionHeader } from "../../components/AdminSection";
import { AdminAppointLeaderScreen } from "./AdminAppointLeaderScreen";
import { AdminOfficesScreen } from "./AdminOfficesScreen";
import { AdminWorkcenterScreen } from "./AdminWorkcenterScreen";
import { StructurePanel } from "./tools/StructurePanel";

type TeamView = "hub" | "appoint" | "offices" | "structure" | "leaders";

/** One place for team and rights: person → role → what they can do. */
export function AdminTeamRightsScreen({ onExit }: { onExit?: () => void } = {}) {
  const [view, setView] = useState<TeamView>("appoint");

  if (view === "offices") {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "1rem", minWidth: 0 }}>
        <AdminBackButton label="К команде и правам" onClick={() => setView("hub")} />
        <AdminSectionHeader title="Должности" description="Роли, набор, заявки, назначения и ответственность." />
        <AdminOfficesScreen />
      </div>
    );
  }

  if (view === "structure") {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "1rem", minWidth: 0 }}>
        <AdminBackButton label="К команде и правам" onClick={() => setView("hub")} />
        <AdminSectionHeader title="Структура" description="Департаменты, направления и устройство команды." />
        <StructurePanel />
      </div>
    );
  }

  if (view === "leaders") {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "1rem", minWidth: 0 }}>
        <AdminBackButton label="К команде и правам" onClick={() => setView("hub")} />
        <AdminSectionHeader title="Лидеры и Пульс" description="Команда чата лидеров, поручения и Пульс недели." />
        <AdminWorkcenterScreen />
      </div>
    );
  }

  if (view === "hub") {
    return (
      <div className="era-admin-hub">
        {onExit && <AdminBackButton label="К людям" onClick={onExit} />}
        <AdminSectionHeader title="Команда и права" description="Роль → должность/зона → пакеты → чат лидеров.">
          <button type="button" className="era-btn-primary" onClick={() => setView("appoint")}>Назначить права</button>
        </AdminSectionHeader>
        <AdminGroup title="Связанное">
          <ActionCell title="Должности" description="Роли, набор и ответственность" leading="▤" onClick={() => setView("offices")} />
          <ActionCell title="Структура" description="Департаменты и направления" leading="⌘" onClick={() => setView("structure")} />
          <ActionCell title="Лидеры и Пульс" description="Чат лидеров и Пульс недели" leading="♦" onClick={() => setView("leaders")} />
        </AdminGroup>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1rem", minWidth: 0 }}>
      {onExit && <AdminBackButton label="К людям" onClick={onExit} />}
      <AdminSectionHeader title="Команда и права" description="Чеклист: роль → должность/зона → пакеты → чат. Без зоны и пакетов «Лидер» остаётся бейджем.">
        <button type="button" onClick={() => setView("hub")}>Ещё: должности и структура</button>
      </AdminSectionHeader>
      <AdminAppointLeaderScreen />
    </div>
  );
}
