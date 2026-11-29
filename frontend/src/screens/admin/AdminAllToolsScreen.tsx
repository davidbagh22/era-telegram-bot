import { useMemo, useState } from "react";
import { ActionCell } from "../../components/ActionCell";
import { EmptyState } from "../../components/EmptyState";

export type AdminToolKey =
  | "participants"
  | "applications"
  | "verification"
  | "development"
  | "career"
  | "leaders-chat"
  | "appoint-leader"
  | "offices"
  | "data-rights"
  | "projects"
  | "offers"
  | "surveys"
  | "comms-tools"
  | "attendance-proofs"
  | "miniapp-editor";

export interface AdminToolItem {
  key: AdminToolKey;
  label: string;
  group: string;
  description: string;
  keywords: string;
}

export const ALL_ADMIN_TOOLS: AdminToolItem[] = [
  { key: "participants", label: "Участники", group: "Люди", description: "Люди, роли, баллы и состояние сообщества", keywords: "люди роли участники профиль баллы" },
  { key: "applications", label: "Заявки", group: "Люди", description: "Новые регистрации и решения по ним", keywords: "регистрации анкеты одобрить" },
  { key: "appoint-leader", label: "Назначить руководителя", group: "Люди", description: "Человек → пакеты функций → права открываются сразу", keywords: "права полномочия делегировать" },
  { key: "offices", label: "Должности", group: "Люди", description: "Роли, набор, заявки, назначения и ответственность", keywords: "офисы должности вакансии" },
  { key: "leaders-chat", label: "Лидеры и Пульс", group: "Команда", description: "Команда чата лидеров, поручения, рассылки и Пульс недели", keywords: "чат лидеров пульс штаб" },
  { key: "career", label: "Портфолио и рекомендации", group: "Люди", description: "Проверка достижений и официальных рекомендательных писем", keywords: "сертификаты портфолио письма" },
  { key: "verification", label: "Проверка состава", group: "Люди", description: "Кампании проверки, напоминания и ручные решения", keywords: "верификация состав" },
  { key: "development", label: "Состояние и развитие", group: "Люди", description: "Добровольные ежемесячные отметки «Мой вектор»", keywords: "вектор чекин развитие" },
  { key: "data-rights", label: "Данные и права", group: "Люди", description: "Запросы на удаление персональных данных", keywords: "удаление приватность экспорт" },
  { key: "projects", label: "Проекты", group: "Работа", description: "Создание, модерация, команды и обложки проектов", keywords: "проекты модерация команды" },
  { key: "offers", label: "Возможности, награды и аукционы", group: "Работа", description: "Партнёры, сертификаты, награды и аукционы", keywords: "партнеры награды аукцион офферы" },
  { key: "attendance-proofs", label: "Фото-подтверждения участия", group: "События", description: "Проверка селфи и подтверждение посещаемости", keywords: "селфи фото явка" },
  { key: "surveys", label: "Опросы", group: "Связь", description: "Обратная связь и активные опросы участников", keywords: "опросы анкеты отзывы" },
  { key: "comms-tools", label: "Центр связи и система", group: "Связь", description: "Чаты, канал ЭРА, автоконтент, приветствия, цели, структура и диагностика", keywords: "чаты канал цитаты автоконтент структура система" },
  { key: "miniapp-editor", label: "Редактировать Мини-апп", group: "Интерфейс", description: "Экраны участника, тексты, кнопки, порядок и видимость блоков", keywords: "редактор экраны орбита афиша" },
];

export function AdminAllToolsScreen({
  onBack,
  onSelect,
}: {
  onBack?: () => void;
  onSelect: (key: AdminToolKey) => void;
}) {
  const [query, setQuery] = useState("");
  const filtered = useMemo(() => {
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
    <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem", minWidth: 0 }}>
      {onBack && (
        <button type="button" onClick={onBack} style={{ alignSelf: "flex-start" }}>
          ← Главная
        </button>
      )}
      <div>
        <h1 style={{ margin: 0, fontSize: "var(--era-text-2xl)" }}>Все инструменты</h1>
        <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-muted)" }}>
          Поиск и доступ ко всем разделам управления ЭРА.
        </p>
      </div>
      <input
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Поиск: участники, заявки, проекты, чаты, роли…"
        aria-label="Поиск инструментов"
        style={{ width: "100%", boxSizing: "border-box" }}
      />
      {filtered.length === 0 ? (
        <EmptyState text="Ничего не найдено по вашему запросу." />
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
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
