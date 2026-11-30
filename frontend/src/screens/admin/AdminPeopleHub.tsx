import { ActionCell } from "../../components/ActionCell";
import { AdminGroup, AdminSectionHeader } from "../../components/AdminSection";
import type { AdminToolKey } from "./AdminAllToolsScreen";

type HubItem = { key: AdminToolKey; title: string; description: string; leading: string };

const GROUPS: { title: string; items: HubItem[] }[] = [
  {
    title: "Участники",
    items: [
      { key: "participants", title: "Участники", description: "Поиск, профиль, роль, баллы и награды", leading: "👥" },
      { key: "applications", title: "Заявки", description: "Новые регистрации и решения по ним", leading: "✓" },
      { key: "verification", title: "Проверка состава", description: "Кампании проверки, напоминания и ручные решения", leading: "◌" },
      { key: "development", title: "Состояние и развитие", description: "Добровольные ежемесячные отметки «Мой вектор»", leading: "↗" },
      { key: "data-rights", title: "Данные и права", description: "Запросы на удаление персональных данных", leading: "⚿" },
    ],
  },
  {
    title: "Задачи",
    items: [
      { key: "tasks-leaders", title: "Задания лидерам", description: "Поручения в чат лидеров: «Беру», ответственный, напоминания и приёмка", leading: "★" },
      { key: "tasks-create", title: "Задания участникам", description: "Открытые задачи: список, удаление и объявление в чатах", leading: "＋" },
      { key: "tasks-review", title: "Проверить результаты", description: "Принять работу, отправить на доработку или отклонить", leading: "✓" },
      { key: "tasks-missions", title: "Задачи сообщества", description: "Запустить авторские задания как реальные задачи", leading: "◎" },
      { key: "leaders-chat", title: "Лидеры и Пульс", description: "Команда чата лидеров, поручения и Пульс недели", leading: "♦" },
    ],
  },
  {
    title: "Роли и команда",
    items: [
      { key: "appoint-leader", title: "Назначить руководителя", description: "Человек → пакеты функций → права открываются сразу", leading: "⚑" },
      { key: "offices", title: "Должности", description: "Роли, набор, заявки, назначения и ответственность", leading: "▤" },
      { key: "team-structure", title: "Структура", description: "Департаменты, направления и устройство команды", leading: "⌘" },
      { key: "team-goals", title: "Цели месяца", description: "Что команда должна довести до результата сейчас", leading: "◎" },
      { key: "team-contacts", title: "Организации", description: "Партнёры, контакты и рабочие отношения ЭРА", leading: "◇" },
    ],
  },
  {
    title: "Проекты и возможности",
    items: [
      { key: "projects", title: "Проекты", description: "Создание, модерация, команды и обложки проектов", leading: "◆" },
      { key: "offers", title: "Возможности, награды и аукционы", description: "Партнёры, сертификаты, награды и аукционы", leading: "🎁" },
    ],
  },
];

export function AdminPeopleHub({
  pendingApplications = null,
  onOpen,
  onCreateTask,
}: {
  pendingApplications?: number | null;
  onOpen: (key: AdminToolKey) => void;
  onCreateTask: () => void;
}) {
  return (
    <div className="era-admin-hub">
      <AdminSectionHeader title="Люди" description="Участники, задачи, роли и проекты команды.">
        <button type="button" className="era-btn-primary" onClick={onCreateTask}>＋ Дать задачу</button>
      </AdminSectionHeader>
      {GROUPS.map((group) => (
        <AdminGroup key={group.title} title={group.title}>
          {group.items.map((item) => (
            <ActionCell
              key={item.key}
              title={item.title}
              description={item.description}
              leading={item.leading}
              badge={item.key === "applications" ? pendingApplications : null}
              onClick={() => onOpen(item.key)}
            />
          ))}
        </AdminGroup>
      ))}
    </div>
  );
}
