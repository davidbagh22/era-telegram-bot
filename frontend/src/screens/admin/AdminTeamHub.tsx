import { type ReactNode, useState } from "react";
import { ActionCell } from "../../components/ActionCell";
import { AdminGroup, AdminSectionHeader } from "../../components/AdminSection";
import { Card } from "../../components/Card";
import type { AdminToolKey } from "./AdminAllToolsScreen";

type HubItem = { key: AdminToolKey; title: string; description: string; leading: string };

// Owner decision 2026-12: managing the team, departments and tasks is its own
// window, separate from «Люди» (participants and applications).
const WORK: HubItem[] = [
  { key: "tasks", title: "Задачи", description: "Поручения лидерам, задания участникам и проверка", leading: "★" },
  { key: "leaders-chat", title: "Лидеры и Пульс", description: "Чат лидеров и Пульс недели", leading: "♦" },
  { key: "team-goals", title: "Цели месяца", description: "Что команда должна довести до результата", leading: "◎" },
];

const STRUCTURE: HubItem[] = [
  { key: "offices", title: "Должности", description: "Роли, набор, заявки и назначения", leading: "▤" },
  { key: "team-structure", title: "Департаменты", description: "Структура и должности", leading: "⌘" },
  { key: "appoint-leader", title: "Права", description: "Человек → роль → что может делать", leading: "⚑" },
];

export function AdminTeamHub({
  onOpen,
  onCreateLeaderTask,
  onCreateParticipantTask,
  space,
}: {
  onOpen: (key: AdminToolKey) => void;
  onCreateLeaderTask: () => void;
  onCreateParticipantTask: () => void;
  /** The leadership space. It shows the ordinary header itself to people without a 2027 appointment. */
  space?: (fallback: ReactNode) => ReactNode;
}) {
  const [chooserOpen, setChooserOpen] = useState(false);
  const cell = (item: HubItem) => (
    <ActionCell key={item.key} title={item.title} description={item.description} leading={item.leading} onClick={() => onOpen(item.key)} />
  );

  const classic = (
    <>
      <AdminSectionHeader title="Команда" description="Задачи, должности, департаменты и права.">
        <button type="button" className="era-btn-primary" onClick={() => setChooserOpen((open) => !open)}>
          {chooserOpen ? "Скрыть выбор" : "＋ Дать задачу"}
        </button>
      </AdminSectionHeader>

      {chooserOpen && (
        <Card style={{ display: "grid", gap: "0.65rem", marginBottom: "0.25rem" }}>
          <div>
            <strong>Что именно создать?</strong>
            <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-secondary)", fontSize: "0.85rem", lineHeight: 1.45 }}>
              Это разные системы. Выберите нужную — кнопка откроет правильную форму.
            </p>
          </div>
          <ActionCell
            title="Поручение лидеру"
            description="Задача руководителю/лидеру зоны: ответственный, чат лидеров, приёмка"
            leading="★"
            onClick={() => {
              setChooserOpen(false);
              onCreateLeaderTask();
            }}
          />
          <ActionCell
            title="Задание участнику"
            description="Открытое задание участникам ЭРА: набор в чаты, заявки «Беру», баллы"
            leading="＋"
            onClick={() => {
              setChooserOpen(false);
              onCreateParticipantTask();
            }}
          />
        </Card>
      )}
    </>
  );

  return (
    <div className="era-admin-hub">
      {space ? space(classic) : classic}
      <AdminGroup title="Работа">{WORK.map(cell)}</AdminGroup>
      <AdminGroup title="Структура">{STRUCTURE.map(cell)}</AdminGroup>
    </div>
  );
}
