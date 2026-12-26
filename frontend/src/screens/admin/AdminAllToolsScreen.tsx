import { indexTools, searchTools } from "./toolSearch";
import { useMemo, useState } from "react";
import { ActionCell } from "../../components/ActionCell";
import { AdminBackButton, AdminSectionHeader } from "../../components/AdminSection";
import { EmptyState } from "../../components/EmptyState";

export type AdminToolKey =
  | "participants"
  | "applications"
  | "verification"
  | "development"
  | "data-rights"
  | "tasks"
  | "tasks-leaders"
  | "tasks-create"
  | "tasks-review"
  | "tasks-missions"
  | "leaders-chat"
  | "appoint-leader"
  | "offices"
  | "team-structure"
  | "team-goals"
  | "team-contacts"
  | "projects"
  | "offers"
  | "events-create"
  | "events-operations"
  | "events-moderation"
  | "events-activities"
  | "attendance-proofs"
  | "career"
  | "broadcast-compose"
  | "broadcast-history"
  | "comms-chats"
  | "comms-greetings"
  | "comms-channel"
  | "comms-autocontent"
  | "surveys"
  | "miniapp-editor";

export type AdminSectionName = "Аналитика" | "События" | "Рассылки" | "Люди" | "Команда";

export interface AdminToolItem {
  key: AdminToolKey;
  label: string;
  group: AdminSectionName;
  description: string;
  keywords: string;
}

export const ALL_ADMIN_TOOLS: AdminToolItem[] = [
  { key: "participants", label: "Участники", group: "Люди", description: "Поиск, профиль, роль, баллы и награды", keywords: "люди роли участники профиль баллы" },
  { key: "applications", label: "Заявки", group: "Люди", description: "Новые регистрации и решения по ним", keywords: "регистрации анкеты одобрить" },
  { key: "verification", label: "Проверка состава", group: "Люди", description: "Кампании проверки, напоминания и ручные решения", keywords: "верификация состав" },
  { key: "development", label: "Состояние и развитие", group: "Люди", description: "Добровольные ежемесячные отметки «Мой вектор»", keywords: "вектор чекин развитие" },
  { key: "data-rights", label: "Данные и права", group: "Люди", description: "Запросы на удаление персональных данных", keywords: "удаление приватность экспорт" },
  { key: "tasks", label: "Задачи", group: "Команда", description: "Поручения лидерам, задания участникам, проверка и задачи сообщества", keywords: "задачи задания поручения проверка" },
  { key: "tasks-leaders", label: "Поручения лидерам", group: "Команда", description: "Поручение лидеру: чат лидеров, ответственный и приёмка", keywords: "задачи лидеры поручения беру" },
  { key: "tasks-create", label: "Задания участникам", group: "Команда", description: "Задание участнику: открытый набор, чаты, баллы", keywords: "задачи задание создать баллы" },
  { key: "tasks-review", label: "Проверить результаты заданий", group: "Команда", description: "Принять, вернуть на доработку или отклонить", keywords: "задачи проверка результаты" },
  { key: "tasks-missions", label: "Задачи сообщества", group: "Команда", description: "Авторские задания как реальные задачи", keywords: "миссии задачи сообщества шаблоны" },
  { key: "leaders-chat", label: "Лидеры и Пульс", group: "Команда", description: "Команда чата лидеров, поручения и Пульс недели", keywords: "чат лидеров пульс штаб" },
  { key: "appoint-leader", label: "Команда и права", group: "Команда", description: "Человек → роль → что может делать", keywords: "права полномочия делегировать руководитель команда" },
  { key: "offices", label: "Должности", group: "Команда", description: "Роли, набор, заявки, назначения и ответственность", keywords: "офисы должности вакансии роли" },
  { key: "team-structure", label: "Структура", group: "Команда", description: "Департаменты, должности и кто за что отвечает", keywords: "структура департаменты направления" },
  { key: "team-goals", label: "Цели месяца", group: "Команда", description: "Что команда должна довести до результата", keywords: "цели месяц фокус" },
  { key: "team-contacts", label: "Организации", group: "Люди", description: "Партнёры, контакты и рабочие отношения", keywords: "организации партнеры контакты" },
  { key: "projects", label: "Проекты", group: "Люди", description: "Создание, модерация, команды и обложки проектов", keywords: "проекты модерация команды" },
  { key: "offers", label: "Возможности, награды и аукционы", group: "Люди", description: "Партнёры, сертификаты, награды и аукционы", keywords: "партнеры награды аукцион офферы" },
  { key: "events-create", label: "Создать мероприятие", group: "События", description: "Черновик или сразу открыть регистрацию", keywords: "мероприятие событие создать" },
  { key: "events-operations", label: "Список мероприятий", group: "События", description: "Карточка, афиша, регистрации, посещаемость", keywords: "мероприятия списки участники посещаемость афиша удалить" },
  { key: "events-moderation", label: "Мероприятия на согласовании", group: "События", description: "Предложения мероприятий от команды", keywords: "согласование модерация мероприятия" },
  { key: "events-activities", label: "Активности после события", group: "События", description: "Задания, материалы и результаты участников", keywords: "активности результаты после события" },
  { key: "attendance-proofs", label: "Фото-подтверждения участия", group: "События", description: "Проверка селфи и подтверждение посещаемости", keywords: "селфи фото явка" },
  { key: "career", label: "Письма и портфолио", group: "События", description: "Проверка достижений и рекомендательных писем (не выдача PDF за мероприятие)", keywords: "письма портфолио рекомендации сертификаты" },
  { key: "broadcast-compose", label: "Написать рассылку", group: "Рассылки", description: "Личные сообщения и выбранные чаты", keywords: "рассылка сообщение уведомление объявление" },
  { key: "broadcast-history", label: "История рассылок", group: "Рассылки", description: "Отправленные и запланированные рассылки", keywords: "рассылки история запланированные" },
  { key: "comms-chats", label: "Чаты", group: "Рассылки", description: "Привязка, доступ, вопросы и ответы, состояние системы", keywords: "чаты привязка система диагностика" },
  { key: "comms-greetings", label: "Приветствия", group: "Рассылки", description: "Как ЭРА встречает новых участников в чатах", keywords: "приветствия чаты новички" },
  { key: "comms-channel", label: "Канал ЭРА", group: "Рассылки", description: "Согласование текста дневной публикации", keywords: "канал публикация согласование" },
  { key: "comms-autocontent", label: "Автоконтент", group: "Рассылки", description: "09:00, 18:00, вызовы недели, темы и праздники", keywords: "автоконтент цитаты праздники" },
  { key: "surveys", label: "Опросы", group: "Рассылки", description: "Обратная связь и активные опросы участников", keywords: "опросы анкеты отзывы" },
  { key: "miniapp-editor", label: "Редактировать Мини-апп", group: "Аналитика", description: "Экраны участника, тексты, кнопки, порядок и видимость блоков", keywords: "редактор экраны орбита афиша интерфейс" },
];

const searchIndex = import.meta.env.VITE_ERA27_TOOL_SEARCH === "1" ? indexTools(ALL_ADMIN_TOOLS) : null;

export function AdminAllToolsScreen({
  onBack,
  onSelect,
}: {
  onBack?: () => void;
  onSelect: (key: AdminToolKey) => void;
}) {
  const [query, setQuery] = useState("");
  const filtered = useMemo(() => {
    if (searchIndex) return searchTools(searchIndex, query);
    const q = query.trim().toLowerCase();
    if (!q) return ALL_ADMIN_TOOLS;
    return ALL_ADMIN_TOOLS.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.description.toLowerCase().includes(q) ||
        item.group.toLowerCase().includes(q) ||
        item.keywords.toLowerCase().includes(q),
    );
  }, [query]);

  return (
    <div className="era-admin-hub">
      {onBack && <AdminBackButton label="К аналитике" onClick={onBack} />}
      <AdminSectionHeader title="Все инструменты" description="Поиск по всем функциям. Под названием указан раздел, где функция живёт." />
      <input
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Поиск: участники, заявки, проекты, чаты, роли…"
        aria-label="Поиск инструментов"
        style={{ width: "100%", boxSizing: "border-box", minHeight: 48 }}
      />
      {searchIndex && query.trim() && (
        <span role="status" aria-live="polite">Найдено инструментов — {filtered.length}</span>
      )}
      {filtered.length === 0 ? (
        <EmptyState text="Ничего не найдено по вашему запросу." />
      ) : (
        <div className="era-admin-group-list">
          {filtered.map((item) => (
            <ActionCell
              key={item.key}
              title={item.label}
              description={`${item.group} · ${item.description}`}
              onClick={() => onSelect(item.key)}
            />
          ))}
        </div>
      )}
    </div>
  );
}
