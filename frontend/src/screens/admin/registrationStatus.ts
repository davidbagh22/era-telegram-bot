/** Shared registration vocabulary for Mini App admin (bot + Excel should match). */

export const REGISTRATION_STATUS_LABELS: Record<string, string> = {
  registered: "Записался",
  will_come: "Подтвердил приход",
  waitlist: "Лист ожидания",
  not_coming: "Не придёт",
  attended: "Был",
  no_show: "Не был",
  cancelled: "Регистрация отменена",
};

export const REGISTRATION_STATUS_HELP: Record<string, string> = {
  registered: "Записался на мероприятие, приход ещё не подтверждал.",
  will_come: "Подтвердил, что придёт.",
  waitlist: "Ждёт свободное место.",
  not_coming: "Сам отказался от участия.",
  attended: "Присутствие подтверждено (код или фото).",
  no_show: "Отмечено, что не пришёл.",
  cancelled: "Регистрация снята организатором или участником.",
};

export function registrationStatusLabel(status: string | null | undefined): string {
  if (!status) return "Статус уточняется";
  return REGISTRATION_STATUS_LABELS[status] ?? "Статус обновлён";
}

export function registrationStatusHelp(status: string | null | undefined): string {
  if (!status) return "Статус ещё уточняется.";
  return REGISTRATION_STATUS_HELP[status] ?? "Краткое пояснение появится позже.";
}
