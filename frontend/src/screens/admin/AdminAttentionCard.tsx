// Every row in «Нужно внимание» must open a screen where the admin can
// actually complete the task. Do not add informational counters here without
// a resolver flow — that creates dead-end rows on the start page.
export const ATTENTION_LABELS = {
  users_pending: "Новые регистрации",
  events_pending: "События на согласовании",
  projects_review: "Проекты на проверке",
  attendance_proofs: "Фото-подтверждения участия",
  activity_results: "Результаты активностей",
  tasks_attention: "Задачи требуют внимания",
  questions: "Обращения ждут ответа",
  rewards: "Заявки на возможности",
  portfolio: "Портфолио на проверке",
  event_waitlist: "Лист ожидания на событиях",
} as const;

export type AttentionKey = keyof typeof ATTENTION_LABELS;
const ATTENTION_ORDER = Object.keys(ATTENTION_LABELS) as AttentionKey[];

export function openNativeQueue(payload: "admin_task_attention" | "admin_question_attention") {
  const url = `https://t.me/ERA_1bot?start=${payload}`;
  if (window.Telegram?.WebApp?.openTelegramLink) {
    window.Telegram.WebApp.openTelegramLink(url);
    window.Telegram.WebApp.close?.();
  } else window.open(url, "_blank", "noopener,noreferrer");
}

export function attentionEntries(metrics: Record<string, number>) {
  return ATTENTION_ORDER
    .map((key) => ({ key, label: ATTENTION_LABELS[key], count: metrics[key] ?? 0 }))
    .filter((item) => item.count > 0);
}

export function AdminAttentionCard({
  metrics,
  loading,
  failed,
  onResolve,
  onOpenDecisions,
}: {
  metrics: Record<string, number> | null;
  loading: boolean;
  failed: boolean;
  onResolve: (key: AttentionKey) => void;
  onOpenDecisions: () => void;
}) {
  const entries = metrics ? attentionEntries(metrics) : [];
  const total = entries.reduce((sum, item) => sum + item.count, 0);
  return (
    <section className="era-admin-attention" aria-label="Нужно внимание" data-testid="admin-attention">
      <div className="era-admin-attention-head">
        <h2>Нужно внимание</h2>
        {total > 0 && <span className="era-admin-attention-total" aria-label={`Всего: ${total}`}>{total}</span>}
      </div>
      {loading && <p className="era-admin-attention-clear">Проверяем очередь…</p>}
      {failed && <p className="era-admin-attention-clear" role="status">Не удалось загрузить очередь. Обновите страницу.</p>}
      {metrics && entries.length === 0 && <p className="era-admin-attention-clear">Срочных решений нет ✓</p>}
      {entries.map((item) => (
        <button key={item.key} type="button" className="era-admin-attention-row" onClick={() => onResolve(item.key)}>
          <span>{item.label}</span>
          <strong>{item.count} →</strong>
        </button>
      ))}
      <button type="button" onClick={onOpenDecisions} style={{ minHeight: 44 }}>
        Очередь решений
      </button>
    </section>
  );
}
