import { useEffect, useMemo, useState } from "react";

import {
  completeAssessment,
  fetchAssessment,
  fetchAssessments,
  saveAssessmentAnswer,
  startAssessment,
} from "../api/development";
import { Card } from "../components/Card";
import { SkeletonCard } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import type {
  AssessmentCard,
  AssessmentResult,
  AssessmentSession,
} from "../types/development";

interface AssessmentExperienceProps {
  onBack: () => void;
}

export function AssessmentExperience({ onBack }: AssessmentExperienceProps) {
  const [items, setItems] = useState<AssessmentCard[] | null>(null);
  const [selected, setSelected] = useState<AssessmentCard | null>(null);
  const [runner, setRunner] = useState<AssessmentSession | null>(null);
  const [result, setResult] = useState<AssessmentResult | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  async function reloadList() {
    try {
      setItems(await fetchAssessments());
    } catch {
      setItems([]);
    }
  }

  useEffect(() => {
    void reloadList();
  }, []);

  async function openAssessment(item: AssessmentCard) {
    setBusy(true);
    try {
      const detail = await fetchAssessment(item.code);
      setSelected(detail);
      setResult(detail.last_result ?? null);
      setRunner(null);
    } catch {
      toast.show("Не удалось открыть исследование.", "error");
    } finally {
      setBusy(false);
    }
  }

  async function begin() {
    if (!selected) return;
    setBusy(true);
    try {
      setResult(null);
      setRunner(await startAssessment(selected.code));
    } catch (error) {
      const message = error instanceof Error ? error.message : "assessment_start_failed";
      if (message === "assessment_age_restricted") {
        toast.show("Это исследование пока недоступно для твоего возраста.", "error");
      } else if (message === "assessment_is_derived") {
        toast.show("Этот раздел собирается автоматически из других результатов.", "error");
      } else {
        toast.show("Не удалось начать исследование.", "error");
      }
    } finally {
      setBusy(false);
    }
  }

  async function answer(questionCode: string, value: number): Promise<boolean> {
    if (!runner) return false;
    setBusy(true);
    try {
      setRunner(await saveAssessmentAnswer(runner.id, questionCode, value));
      return true;
    } catch {
      toast.show("Ответ не сохранился. Попробуй ещё раз.", "error");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function finalizeAssessment() {
    if (!runner) return;
    setBusy(true);
    try {
      const completed = await completeAssessment(runner.id);
      setResult(completed);
      setRunner(null);
      await reloadList();
      if (completed.points_awarded && completed.points_awarded > 0) {
        toast.show(`+${completed.points_awarded} баллов за исследование`, "success");
      }
    } catch {
      toast.show("Не удалось завершить исследование. Проверь ответы и попробуй ещё раз.", "error");
    } finally {
      setBusy(false);
    }
  }

  const ordered = useMemo(() => {
    if (!items) return null;
    const priority = ["WHO5_RU", "ERA_RIASEC_RU", "ERA_NEEDS_RU"];
    return [...items].sort((a, b) => {
      const ai = priority.indexOf(a.code);
      const bi = priority.indexOf(b.code);
      return (ai === -1 ? 99 : ai) - (bi === -1 ? 99 : bi);
    });
  }, [items]);
  const who5Done = Boolean(items?.find((item) => item.code === "WHO5_RU")?.last_result);

  if (runner) {
    return (
      <AssessmentRunner
        session={runner}
        busy={busy}
        onAnswer={answer}
        onComplete={finalizeAssessment}
        onBack={() => setRunner(null)}
      />
    );
  }

  if (selected) {
    return (
      <AssessmentDetail
        item={selected}
        result={result}
        busy={busy}
        onStart={begin}
        onOpenNext={(code) => {
          const next = items?.find((entry) => entry.code === code);
          if (next) void openAssessment(next);
        }}
        onBack={() => {
          setSelected(null);
          setResult(null);
        }}
      />
    );
  }

  return (
    <div className="era-page" style={{ padding: "1.2rem", display: "grid", gap: 10 }}>
      <Header title="Все исследования" onBack={onBack} />
      <p style={{ marginTop: 0, color: "var(--era-text-muted)" }}>
        Начни с короткого «Как мне сейчас?» (~2 мин) — дальше откроется лестница интересов и потребностей.
      </p>
      {ordered === null ? (
        <>
          <SkeletonCard />
          <SkeletonCard />
        </>
      ) : ordered.length === 0 ? (
        <Card>
          <strong>Исследования временно недоступны</strong>
          <p>Попробуй открыть раздел ещё раз.</p>
        </Card>
      ) : (
        ordered.map((item) => {
          const lockedHint =
            !who5Done && item.code !== "WHO5_RU" && item.construct_type !== "derived"
              ? "Сначала короткий тест самочувствия"
              : null;
          return (
            <Card key={item.code} onClick={busy ? undefined : () => void openAssessment(item)}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 12 }}>
                <strong>{item.title}</strong>
                {item.last_result ? <span aria-label="Пройдено">✓</span> : null}
              </div>
              <p style={{ color: "var(--era-text-muted)" }}>{item.description}</p>
              <small>
                {item.estimated_minutes > 0 ? `≈ ${item.estimated_minutes} мин` : "Собирается автоматически"}
                {item.question_count ? ` · ${item.question_count} вопросов` : ""}
                {lockedHint ? ` · ${lockedHint}` : ""}
              </small>
            </Card>
          );
        })
      )}
    </div>
  );
}

function AssessmentDetail({
  item,
  result,
  busy,
  onStart,
  onOpenNext,
  onBack,
}: {
  item: AssessmentCard;
  result: AssessmentResult | null;
  busy: boolean;
  onStart: () => void;
  onOpenNext?: (code: string) => void;
  onBack: () => void;
}) {
  const isDerived = item.construct_type === "derived";
  return (
    <div className="era-page" style={{ padding: "1.2rem", display: "grid", gap: 10 }}>
      <Header title={item.title} onBack={onBack} />
      {item.description ? <p style={{ margin: 0, color: "var(--era-text-secondary)", lineHeight: 1.45 }}>{item.description}</p> : null}
      {item.notice ? <p style={{ color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)", margin: 0 }}>{item.notice}</p> : null}

      {isDerived ? (
        <Card>
          <strong>{item.strengths?.length ? "Что уже видно" : "Нужно немного данных"}</strong>
          {item.strengths?.length ? (
            <ul>
              {item.strengths.map((strength) => (
                <li key={strength}>{strength}</li>
              ))}
            </ul>
          ) : (
            <p>Пройди базовые исследования — после этого здесь появится аккуратный синтез выраженных сторон.</p>
          )}
          {item.interest_code?.length ? <p>Код интересов: {item.interest_code.join("–")}</p> : null}
        </Card>
      ) : (
        <>
          {result ? <AssessmentResultCard result={result} onOpenNext={onOpenNext} /> : null}
          <button className="era-btn-primary" disabled={!item.available || busy} onClick={onStart}>
            {result ? "Пройти ещё раз" : "Начать"}
          </button>
          <small style={{ color: "var(--era-text-muted)" }}>
            {item.question_count ?? "—"} вопросов · примерно {item.estimated_minutes} мин · ответы сохраняются сразу
          </small>
        </>
      )}

      <details style={{ color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>
        <summary style={{ minHeight: 44, display: "flex", alignItems: "center", gap: "0.4rem", cursor: "pointer", color: "var(--era-cyan)", fontWeight: 700 }}>О методике и данных <span aria-hidden="true">↓</span></summary>
        <p>{item.methodology}</p>
        <p>Источник: {item.source}{item.version ? ` · версия ${item.version}` : ""}</p>
        {item.validation_note ? <p>{item.validation_note}</p> : null}
        <p>
          Ты видишь полный результат. Команда ЭРА получает только те итоговые показатели развития, которыми ты разрешил делиться. Сырые ответы и личные заметки не используются для рейтинга, отбора в проекты или назначения ролей.
        </p>
      </details>
    </div>
  );
}

function AssessmentRunner({
  session,
  busy,
  onAnswer,
  onComplete,
  onBack,
}: {
  session: AssessmentSession;
  busy: boolean;
  onAnswer: (questionCode: string, value: number) => Promise<boolean>;
  onComplete: () => Promise<void>;
  onBack: () => void;
}) {
  const firstUnanswered = useMemo(() => {
    const index = session.questions.findIndex((question) => session.answers[question.code] === undefined);
    return index === -1 ? Math.max(0, session.questions.length - 1) : index;
  }, [session.questions, session.answers]);
  const [cursor, setCursor] = useState(firstUnanswered);
  const [reviewing, setReviewing] = useState(session.answered_count === session.question_count);

  useEffect(() => {
    if (session.answered_count === session.question_count) setReviewing(true);
  }, [session.answered_count, session.question_count]);

  useEffect(() => {
    if (cursor >= session.questions.length) setCursor(Math.max(0, session.questions.length - 1));
  }, [cursor, session.questions.length]);

  const current = session.questions[cursor];
  const progress = session.question_count
    ? Math.round((session.answered_count / session.question_count) * 100)
    : 0;

  if (!current) {
    return (
      <div className="era-page" style={{ padding: "1.2rem" }}>
        <SkeletonCard />
      </div>
    );
  }

  if (reviewing) {
    return (
      <div className="era-page" style={{ padding: "1.2rem", display: "grid", gap: 12 }}>
        <Header title={session.title} onBack={onBack} />
        <Card gradient>
          <small>ГОТОВО К РЕЗУЛЬТАТУ</small>
          <h2 style={{ marginBottom: 6 }}>Все ответы сохранены</h2>
          <p style={{ margin: 0, color: "var(--era-text-secondary)" }}>
            До отправки можно вернуться и изменить любой ответ. После завершения эта сессия останется отдельной записью в истории.
          </p>
        </Card>
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setCursor(Math.max(0, session.questions.length - 1));
            setReviewing(false);
          }}
        >
          ← Проверить последний ответ
        </button>
        <button className="era-btn-primary" disabled={busy} onClick={() => void onComplete()}>
          {busy ? "Сохраняем…" : "Получить результат"}
        </button>
        <button disabled={busy} onClick={onBack}>Продолжить позже</button>
      </div>
    );
  }

  const selectedValue = session.answers[current.code];
  return (
    <div className="era-page" style={{ padding: "1.2rem", display: "grid", gap: 10 }}>
      <Header title={session.title} onBack={onBack} />
      <div aria-label={`Прогресс ${progress}%`} style={{ display: "grid", gap: 6 }}>
        <div
          style={{
            height: 6,
            borderRadius: 999,
            background: "var(--era-ring-track)",
            overflow: "hidden",
          }}
        >
          <div
            style={{
              width: `${progress}%`,
              height: "100%",
              background: "var(--era-red)",
              transition: "width .2s ease",
            }}
          />
        </div>
        <small style={{ color: "var(--era-text-muted)" }}>
          {cursor + 1} из {session.question_count} · ещё около {Math.max(1, Math.ceil((session.question_count - session.answered_count) * 0.12))} мин
        </small>
      </div>

      <Card>
        <h2 style={{ margin: 0 }}>{current.text}</h2>
      </Card>

      <div style={{ display: "grid", gap: 8 }}>
        {current.options.map((option) => (
          <button
            key={option.value}
            disabled={busy}
            aria-pressed={selectedValue === option.value}
            style={{
              minHeight: 52,
              textAlign: "left",
              borderColor: selectedValue === option.value ? "var(--era-red)" : undefined,
            }}
            onClick={async () => {
              const saved = await onAnswer(current.code, option.value);
              if (!saved) return;
              // Re-answering the last item after «Проверить последний ответ» does not
              // change answered_count, so the review effect alone never re-fires.
              // Only enter review after a successful save so a failed last answer stays
              // on the question for retry instead of claiming «Все ответы сохранены».
              if (cursor < session.questions.length - 1) setCursor(cursor + 1);
              else setReviewing(true);
            }}
          >
            {option.label}
          </button>
        ))}
      </div>

      {cursor > 0 ? (
        <button disabled={busy} onClick={() => setCursor(cursor - 1)}>← Предыдущий вопрос</button>
      ) : null}
      <button disabled={busy} onClick={onBack}>Продолжить позже</button>
      <small style={{ color: "var(--era-text-muted)" }}>
        Каждый ответ сохраняется сразу. Можно выйти и вернуться позже без потери данных.
      </small>
    </div>
  );
}

function AssessmentResultCard({
  result,
  onOpenNext,
}: {
  result: AssessmentResult;
  onOpenNext?: (code: string) => void;
}) {
  const entries = Object.entries(result.scores);
  const shareText = [
    `Мой профиль ЭРА: ${result.interpretation?.title ?? result.title}`,
    result.interpretation?.summary,
    result.points_awarded ? `+${result.points_awarded} баллов за исследование` : null,
  ]
    .filter(Boolean)
    .join("\n");

  return (
    <>
      <Card gradient style={{ animation: "era-success-pop 420ms cubic-bezier(0.22, 1, 0.36, 1)" }}>
        <small>ТВОЙ ПРОФИЛЬ ЭРА</small>
        <h2>{result.interpretation?.title ?? result.title}</h2>
        <p>{result.interpretation?.summary}</p>
        {!!result.points_awarded && result.points_awarded > 0 ? (
          <p style={{ margin: "0.75rem 0 0", fontWeight: 800, color: "var(--era-cyan)" }}>
            +{result.points_awarded} баллов · исследование засчитано
          </p>
        ) : null}
      </Card>
      {entries.length > 1 ? (
        <Card>
          <strong>Твоя карта</strong>
          <div style={{ display: "grid", gap: 8, marginTop: 10 }}>
            {entries.map(([scale, score]) => (
              <div key={scale} style={{ display: "grid", gap: 3 }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 12 }}>
                  <span>{prettyScale(scale)}</span>
                  <strong>{Math.round(score.normalized)}</strong>
                </div>
                <div style={{ height: 5, borderRadius: 999, background: "var(--era-ring-track)" }}>
                  <div
                    style={{
                      width: `${Math.max(0, Math.min(100, score.normalized))}%`,
                      height: "100%",
                      borderRadius: 999,
                      background: "var(--era-violet)",
                    }}
                  />
                </div>
              </div>
            ))}
          </div>
        </Card>
      ) : null}
      <div style={{ display: "grid", gap: "0.55rem" }}>
        <button
          type="button"
          className="era-btn-signal"
          onClick={() => {
            window.location.hash = "#/events";
          }}
        >
          Подобрать событие →
        </button>
        {result.next_unlock && onOpenNext ? (
          <button type="button" className="era-btn-primary" onClick={() => onOpenNext(result.next_unlock!.code)}>
            Дальше: {result.next_unlock.title}
          </button>
        ) : null}
        <button
          type="button"
          className="era-btn-secondary"
          onClick={() => {
            void navigator.clipboard?.writeText(shareText).catch(() => undefined);
          }}
        >
          Скопировать карточку профиля
        </button>
      </div>
      {result.next_unlock ? (
        <p style={{ color: "var(--era-text-muted)", margin: 0 }}>{result.next_unlock.hint}</p>
      ) : null}
      <p style={{ color: "var(--era-text-muted)" }}>
        {result.interpretation?.note ?? result.notice}
      </p>
    </>
  );
}

function prettyScale(scale: string): string {
  const labels: Record<string, string> = {
    wellbeing: "Самочувствие",
    self_efficacy: "Самоэффективность",
    extraversion: "Проявленность",
    agreeableness: "Взаимодействие",
    conscientiousness: "Организованность",
    emotional_stability: "Устойчивость",
    intellect: "Идеи и воображение",
    R: "Практическое",
    I: "Исследовательское",
    A: "Творческое",
    S: "Социальное",
    E: "Предпринимательское",
    C: "Организационное",
    autonomy: "Самостоятельность",
    competence: "Компетентность",
    relatedness: "Связь с людьми",
  };
  return labels[scale] ?? scale;
}

function Header({ title, onBack }: { title: string; onBack: () => void }) {
  return (
    <header style={{ display: "flex", alignItems: "center", gap: 8 }}>
      <button onClick={onBack} aria-label="Назад">←</button>
      <h1 style={{ margin: 0 }}>{title}</h1>
    </header>
  );
}
