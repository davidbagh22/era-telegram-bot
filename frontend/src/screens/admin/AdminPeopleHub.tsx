import { useState } from "react";
import { ActionCell } from "../../components/ActionCell";
import { AdminGroup, AdminSectionHeader } from "../../components/AdminSection";
import { Card } from "../../components/Card";
import type { AdminToolKey } from "./AdminAllToolsScreen";

type HubItem = { key: AdminToolKey; title: string; description: string; leading: string };

type HubGroup = { id: string; title: string; description: string; leading: string; items: HubItem[] };
type HubEntry = HubItem | HubGroup;

const isGroup = (entry: HubEntry): entry is HubGroup => "items" in entry;

// Similar tools are gathered under one entry; every tool is still one tap
// away inside its group, so nothing is lost.
const TEAM: HubGroup = {
  id: "team",
  title: "Команда",
  description: "Должности, структура, права, лидеры и цели",
  leading: "⚑",
  items: [
    { key: "offices", title: "Должности", description: "Роли, набор, заявки и назначения", leading: "▤" },
    { key: "team-structure", title: "Структура", description: "Департаменты и направления", leading: "⌘" },
    { key: "appoint-leader", title: "Команда и права", description: "Роль → должность/зона → пакеты → чат", leading: "⚑" },
    { key: "leaders-chat", title: "Лидеры и Пульс", description: "Чат лидеров и Пульс недели", leading: "♦" },
    { key: "team-goals", title: "Цели месяца", description: "Что команда должна довести до результата", leading: "◎" },
  ],
};

const PARTNERS: HubGroup = {
  id: "partners",
  title: "Партнёры и награды",
  description: "Организации, возможности, сертификаты и аукционы",
  leading: "🎁",
  items: [
    { key: "team-contacts", title: "Организации", description: "Партнёры и рабочие контакты", leading: "◇" },
    { key: "offers", title: "Возможности и награды", description: "Партнёры, сертификаты, награды и аукционы", leading: "🎁" },
  ],
};

const PRIMARY: HubEntry[] = [
  { key: "participants", title: "Участники", description: "Поиск, профиль, роль, баллы и награды", leading: "👥" },
  { key: "applications", title: "Заявки", description: "Новые регистрации и решения по ним", leading: "✓" },
  { key: "tasks", title: "Задачи", description: "Поручения, задания участникам, проверка и задачи сообщества", leading: "★" },
  TEAM,
  { key: "projects", title: "Проекты", description: "Создание, модерация, команды и обложки проектов", leading: "◆" },
];

const MORE: HubEntry[] = [
  PARTNERS,
  { key: "development", title: "Состояние и развитие", description: "Ежемесячные отметки «Мой вектор»", leading: "↗" },
  { key: "verification", title: "Проверка состава", description: "Кампании проверки и ручные решения", leading: "◌" },
  { key: "data-rights", title: "Данные и права", description: "Запросы на удаление персональных данных", leading: "⚿" },
];

export function AdminPeopleHub({
  pendingApplications = null,
  onOpen,
  onCreateLeaderTask,
  onCreateParticipantTask,
}: {
  pendingApplications?: number | null;
  onOpen: (key: AdminToolKey) => void;
  onCreateLeaderTask: () => void;
  onCreateParticipantTask: () => void;
}) {
  const [chooserOpen, setChooserOpen] = useState(false);
  const [openGroup, setOpenGroup] = useState<string | null>(null);

  const renderEntry = (item: HubEntry) => {
    if (!isGroup(item)) {
      return (
        <ActionCell
          key={item.key}
          title={item.title}
          description={item.description}
          leading={item.leading}
          badge={item.key === "applications" ? pendingApplications : null}
          onClick={() => onOpen(item.key)}
        />
      );
    }
    const group = item;
    const expanded = openGroup === group.id;
    return (
      <div key={group.id} style={{ display: "grid", gap: "0.5rem" }}>
        <ActionCell
          title={group.title}
          description={group.description}
          leading={group.leading}
          onClick={() => setOpenGroup(expanded ? null : group.id)}
        />
        {expanded && (
          <div style={{ display: "grid", gap: "0.5rem", paddingLeft: "0.75rem" }}>
            {group.items.map((tool) => (
              <ActionCell
                key={tool.key}
                title={tool.title}
                description={tool.description}
                leading={tool.leading}
                onClick={() => onOpen(tool.key)}
              />
            ))}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="era-admin-hub">
      <AdminSectionHeader title="Люди" description="Участники, задачи, команда и проекты.">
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

      <AdminGroup title="Главное">
        {PRIMARY.map(renderEntry)}
      </AdminGroup>
      <details className="era-admin-group">
        <summary style={{ cursor: "pointer", fontWeight: 700, marginBottom: "0.5rem" }}>Ещё</summary>
        <AdminGroup title="Редкое">{MORE.map(renderEntry)}</AdminGroup>
      </details>
    </div>
  );
}
