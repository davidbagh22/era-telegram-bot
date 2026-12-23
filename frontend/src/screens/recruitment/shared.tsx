import { useRef, useState } from "react";
import type { Application, Campaign, Dashboard } from "../../types/recruitment2027";
import { ApiError } from "../../api/client";

export const statusTitle: Record<Application["status"], string> = {
  draft: "Черновик", submitted: "Заявка принята", interview: "Собеседование и практика",
  recommended: "На решении председателя", reserve: "Кадровый резерв", rejected: "Отбор завершён без назначения",
  approved: "Кандидатура одобрена", appointed: "Назначение оформлено", withdrawn: "Заявка отозвана",
};

export const campaignTitle: Record<Campaign["status"], string> = {
  scheduled: "Скоро открытие", open: "Принимаем заявки", review: "Идёт отбор",
  closed: "Набор завершён", cancelled: "Набор отменён",
};

export function formatDate(value: string) {
  return new Date(value).toLocaleString("ru-RU", {
    timeZone: "Asia/Yerevan", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

// datetime-local has no time zone. Display and send every date in Yerevan time, including on a device abroad.
export function localDate(value: string) {
  return new Date(Date.parse(value) + 4 * 3_600_000).toISOString().slice(0, 16);
}

export function toISO(value: string) {
  return value.slice(0, 16) + ":00+04:00";
}

export function isOpen(board: Dashboard, key: string) {
  return board.campaign?.status === "open" && board.campaign.positions.includes(key) &&
    board.roles.some(role => role.key === key && role.vacant);
}

export function failure(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Сессия завершилась. Откройте Mini App заново.";
    if (error.status < 500 && /[А-Яа-яЁё]/.test(error.message)) return error.message;
    if (error.status === 403) return "Для этого действия нужен другой уровень доступа.";
    if (error.status === 404) return "Раздел или заявка сейчас недоступны.";
    if (error.status === 409) return "Данные изменились. Обновите экран и сверьте статус.";
    if (error.status === 429) return "Слишком много запросов. Попробуйте через минуту.";
    if (error.status === 422 || error.status === 400) return "Проверьте поля и сроки.";
  }
  return "Нет ответа от сервера. Проверьте соединение и обновите статус перед повтором.";
}

export type Refresh = (message?: string) => void;

// Keep form input on a failed request and guard repeated taps until the first request resolves.
export function useAction() {
  const lock = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run(action: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setError("");
    setBusy(true);
    try {
      await action();
    } catch (e) {
      setError(failure(e));
    } finally {
      setBusy(false);
      lock.current = false;
    }
  }
  return { busy, run, clear: () => setError(""), notice: error ? <p role="alert">{error}</p> : null };
}

export const criteria = [
  ["Понимание целей ЭРА", 10], ["Мотивация и ответственность", 15],
  ["Самостоятельность", 15], ["Первые 30 дней", 15],
  ["Конкретность", 2], ["Реалистичность", 2], ["Польза для участников", 2],
  ["Работа с людьми", 15], ["Доступность", 10],
] as const;

export function scoreTotal(scores: number[]) {
  const [goals, motivation, initiative, plan, clarity, feasibility, benefit, teamwork, availability] = scores;
  return Math.round(goals + motivation + initiative + plan + (clarity + feasibility + benefit) * 20 / 6 + teamwork + availability);
}

export const bands = [
  ["85–100", "К назначению"], ["70–84", "Дополнительное рассмотрение"],
  ["55–69", "Резерв или команда с согласия кандидата"], ["0–54", "Рекомендации по развитию"],
] as const;

export function recommendation(total: number) {
  return bands[total >= 85 ? 0 : total >= 70 ? 1 : total >= 55 ? 2 : 3][1];
}

export function Answers({ questions, answers }: { questions: string[]; answers: string[] }) {
  return <dl>{questions.map((q, index) => (
    <div key={q}><dt>{index + 1}. {q}</dt><dd>{answers[index]?.trim() || "Без ответа"}</dd></div>
  ))}</dl>;
}
