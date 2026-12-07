export const STATUS_LABELS: Record<string, string> = {
  approved: "Одобрено",
  pending: "Ожидает",
  needs_info: "Нужны данные",
  rejected: "Отклонено",
  draft: "Черновик",
  new: "Новая",
  published: "Опубликовано",
  pending_approval: "На согласовании",
  registration_open: "Регистрация открыта",
  registration_closed: "Регистрация закрыта",
  active: "Активно",
  initial_review: "Первичная проверка",
  venue_review: "Согласование площадки",
  needs_revision: "Нужна доработка",
  in_progress: "В работе",
  review: "На проверке",
  overdue: "Просрочено",
  completed: "Завершено",
  report_submitted: "Отчёт сдан",
  cancelled: "Отменено",
  done: "Готово",
  scheduled: "Запланировано",
  sending: "Отправляется",
  sent: "Отправлено",
  partial: "Отправлено частично",
  failed: "Ошибка отправки",
  review_required: "Нужна проверка доставки",
  registered: "Записался",
  will_come: "Подтвердил приход",
  waitlist: "Лист ожидания",
  not_coming: "Не придёт",
  attended: "Был",
  no_show: "Не был",
};

export function statusLabel(status: string | null | undefined): string {
  if (!status) return "—";
  return STATUS_LABELS[status] ?? "Статус уточняется";
}

function parseServerDate(value: string): Date {
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(value);
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(value);
  return new Date(hasZone || dateOnly ? value : `${value}Z`);
}

/** «29 ноября, 18:00» in Yerevan time; empty string for missing or broken values. */
export function formatYerevanDateTime(value: string | null | undefined): string {
  if (!value) return "";
  const date = parseServerDate(value);
  if (Number.isNaN(date.getTime())) return "";
  const day = new Intl.DateTimeFormat("ru-RU", { timeZone: "Asia/Yerevan", day: "numeric", month: "long" }).format(date);
  const time = new Intl.DateTimeFormat("ru-RU", { timeZone: "Asia/Yerevan", hour: "2-digit", minute: "2-digit" }).format(date);
  return `${day}, ${time}`;
}

/** «29 ноября» for a plain YYYY-MM-DD calendar date. */
export function formatCalendarDate(value: string | null | undefined): string {
  if (!value) return "";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!match) return value;
  const date = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]), 12));
  return new Intl.DateTimeFormat("ru-RU", { timeZone: "UTC", day: "numeric", month: "long" }).format(date);
}
