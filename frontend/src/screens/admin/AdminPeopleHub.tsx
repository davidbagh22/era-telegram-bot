import { useState } from "react";
import { ActionCell } from "../../components/ActionCell";
import { AdminGroup, AdminSectionHeader } from "../../components/AdminSection";
import { Card } from "../../components/Card";
import type { AdminToolKey } from "./AdminAllToolsScreen";

type HubItem = { key: AdminToolKey; title: string; description: string; leading: string };

const PRIMARY: HubItem[] = [
  { key: "participants", title: "Участники", description: "Поиск, профиль, роль, баллы и награды", leading: "👥" },
  { key: "applications", title: "Заявки", description: "Новые регистрации и решения по ним", leading: "✓" },
  { key: "tasks-leaders", title: "Задачи", description: "Поручения лидерам и задания участникам, проверка результатов", leading: "★" },
  { key: "appoint-leader", title: "Команда и права", description: "Роль → должность/зона → пакеты → чат", leading: "⚑" },
  { key: "projects", title: "Проекты", description: "Создание, модерация, команды и обложки проектов", leading: "◆" },
];

const MORE: HubItem[] = [
  { key: "tasks-create", title: "Задания участникам", description: "Открытые задачи: список, удаление и объявление", leading: "＋" },
  { key: "tasks-review", title: "Проверить результаты", description: "Принять работу или отправить на доработку", leading: "✓" },
  { key: "tasks-missions", title: "Задачи сообщества", description: "Авторские задания как реальные задачи", leading: "◎" },
  { key: "verification", title: "Проверка состава", description: "Кампании проверки и ручные решения", leading: "◌" },
  { key: "development", title: "Состояние и развитие", description: "Ежемесячные отметки «Мой вектор»", leading: "↗" },
  { key: "data-rights", title: "Данные и права", description: "Запросы на удаление персональных данных", leading: "⚿" },
  { key: "offices", title: "Должности", description: "Роли, набор, заявки и назначения", leading: "▤" },
  { key: "team-structure", title: "Структура", description: "Департаменты и направления", leading: "⌘" },
  { key: "leaders-chat", title: "Лидеры и Пульс", description: "Чат лидеров и Пульс недели", leading: "♦" },
  { key: "team-goals", title: "Цели месяца", description: "Что команда должна довести до результата", leading: "◎" },
  { key: "team-contacts", title: "Организации", description: "Партнёры и рабочие контакты", leading: "◇" },
  { key: "offers", title: "Возможности и награды", description: "Партнёры, сертификаты, награды и аукционы", leading: "🎁" },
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
        {PRIMARY.map((item) => (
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
      <details className="era-admin-group">
        <summary style={{ cursor: "pointer", fontWeight: 700, marginBottom: "0.5rem" }}>Ещё</summary>
        <AdminGroup title="Редкое">
          {MORE.map((item) => (
            <ActionCell
              key={item.key}
              title={item.title}
              description={item.description}
              leading={item.leading}
              onClick={() => onOpen(item.key)}
            />
          ))}
        </AdminGroup>
      </details>
    </div>
  );
}
