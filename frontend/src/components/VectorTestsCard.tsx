import { useEffect, useRef, useState } from "react";
import {
  acceptDevelopmentConsent,
  completeAssessment,
  fetchTestPath,
  saveAssessmentAnswer,
  startAssessment,
} from "../api/development";
import { successHaptic } from "../telegram/webApp";
import type { AssessmentResult, AssessmentSession, ContributionKind, TestPath } from "../types/development";
import { pluralRu } from "../utils/plural";
import { Card } from "./Card";
import { Skeleton } from "./Skeleton";
import { TestOrbit } from "./TestOrbit";
import { useToast } from "./Toast";

const LATER_KEY = "era.tests.later";
/** A second quick tap must not answer the question that just slid in. */
const TAP_GUARD_MS = 300;

const FIT_LABELS: Record<ContributionKind, string> = {
  projects: "Проекты",
  events: "События",
  tasks: "Задачи",
  volunteer: "Волонтёрство",
  leadership: "Лидерство",
};

const today = () => new Date().toDateString();

function postponedToday(): boolean {
  try { return localStorage.getItem(LATER_KEY) === today(); } catch { return false; }
}

interface VectorTestsCardProps {
  path: TestPath | null;
  stage: number;
  onPath: (path: TestPath) => void;
  onPoints: (points: number) => void;
  onOpenVector: () => void;
  onOpenContribution: (kind: ContributionKind) => void;
}

/**
 * «Мой вектор» questions right on the «Я» screen: one question at a time,
 * each answer is saved at once, so a participant can answer one and leave.
 */
export function VectorTestsCard({ path, onPath, onPoints, onOpenVector, onOpenContribution, stage }: VectorTestsCardProps) {
  const toast = useToast();
  const [session, setSession] = useState<AssessmentSession | null>(null);
  const [cursor, setCursor] = useState(0);
  const [result, setResult] = useState<AssessmentResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [later, setLater] = useState(postponedToday);
  const focusTarget = useRef<HTMLElement | null>(null);
  const moved = useRef(false);
  const shownAt = useRef(0);

  const next = path?.next ?? null;
  const question = session ? session.questions[cursor] ?? null : next?.question ?? null;
  const step = result ? "result" : question?.code ?? "end";

  useEffect(() => {
    shownAt.current = Date.now();
    // Only after an action here: opening the screen must not steal the focus.
    if (moved.current) focusTarget.current?.focus({ preventScroll: true });
  }, [step]);

  if (!path) return <Card><Skeleton height="104px" /></Card>;
  if (path.total === 0) return null;
  const answeredAll = !question;

  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    moved.current = true;
    try {
      await action();
    } catch {
      toast.show("Не сохранилось. Проверь соединение и попробуй ещё раз.", "error");
    } finally {
      setBusy(false);
    }
  }

  const postpone = (value: boolean) => {
    setLater(value);
    try { if (value) localStorage.setItem(LATER_KEY, today()); else localStorage.removeItem(LATER_KEY); } catch { /* private mode */ }
  };

  const begin = () => run(async () => {
    await acceptDevelopmentConsent(true);
    onPath({ ...path, consent_required: false });
  });

  const answer = (value: number) => {
    if (!next || !question || Date.now() - shownAt.current < TAP_GUARD_MS) return;
    void run(async () => {
      const id = session?.id ?? (await startAssessment(next.code)).id;
      const saved = await saveAssessmentAnswer(id, question.code, value);
      const index = saved.questions.findIndex((item) => item.code === question.code);
      setSession(saved);
      setCursor(index + 1);
    });
  };

  const back = () => run(async () => {
    if (!next) return;
    const current = session ?? await startAssessment(next.code);
    setCursor(Math.max(0, (session ? cursor : current.answered_count) - 1));
    setSession(current);
  });

  const finish = () => run(async () => {
    if (!next) return;
    const completed = await completeAssessment(session?.id ?? (await startAssessment(next.code)).id);
    // The test is saved from here on, whatever happens to the refresh below.
    const points = completed.points_awarded ?? 0;
    onPath({
      ...path,
      done: path.done + 1,
      tests: path.tests.map((item) => (item.code === next.code ? { ...item, done: true, finished_at: completed.completed_at ?? new Date().toISOString() } : item)),
    });
    setResult(completed);
    setSession(null);
    setCursor(0);
    onPoints(points);
    successHaptic();
    await fetchTestPath().then(onPath).catch(() => undefined);
  });

  const goNext = () => run(async () => {
    // A failed refresh still points at the finished test: ask again first.
    const fresh = next && next.code === result?.assessment_code ? await fetchTestPath() : path;
    onPath(fresh);
    setResult(null);
    if (!fresh.next) onOpenVector();
  });

  const total = next?.question_count ?? 0;
  const position = session ? cursor + 1 : (next?.answered_count ?? 0) + 1;
  let heading = "Мои тесты";
  let hint = `${path.total} ${pluralRu(path.total, "тест", "теста", "тестов")} о тебе, первый на 2 минуты`;
  if (result) {
    heading = "Тест пройден!";
    hint = result.points_awarded ? `+${result.points_awarded} ${pluralRu(result.points_awarded, "балл", "балла", "баллов")}` : result.title;
  } else if (!next) {
    heading = "Все тесты пройдены";
    hint = "Твоя карта собрана полностью";
  } else if (!path.consent_required) {
    heading = next.title;
    hint = answeredAll ? "Все ответы сохранены" : `Вопрос ${position} из ${total}`;
  }
  const nextTitle = path.tests.find((item) => !item.done)?.title;
  const open = !later || result !== null;

  return (
    <Card>
      <section aria-label="Мои тесты" style={{ display: "grid", gap: "0.9rem", minWidth: 0 }}>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.9rem" }}>
          <TestOrbit stage={stage} tests={path.tests} landed={result?.assessment_code} />
          <div style={{ flex: "1 1 9rem", minWidth: 0 }}>
            <h2 style={{ margin: 0, fontSize: "var(--era-text-lg)", lineHeight: 1.25, overflowWrap: "break-word" }}>{heading}</h2>
            <p role="status" style={{ margin: "0.3rem 0 0", color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>{hint}</p>
          </div>
        </div>

        {result ? (
          <div className="era-test-question" style={{ display: "grid", gap: "0.7rem" }}>
            <p ref={(node) => { focusTarget.current = node; }} tabIndex={-1} style={{ margin: 0, lineHeight: 1.45, outline: "none" }}>{result.interpretation?.summary}</p>
            {(result.interpretation?.note ?? result.notice) && <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>{result.interpretation?.note ?? result.notice}</p>}
            <button type="button" className="era-btn-primary" disabled={busy} onClick={() => void goNext()}>
              {nextTitle ? `Дальше: ${nextTitle}` : "Открыть мой вектор"}
            </button>
          </div>
        ) : !next ? (
          <button type="button" className="era-btn-primary" onClick={onOpenVector}>Открыть мой вектор</button>
        ) : !open ? (
          <button type="button" className="era-btn-primary" onClick={() => postpone(false)}>{path.done > 0 || next.answered_count > 0 ? "Продолжить" : "Начать"}</button>
        ) : path.consent_required ? (
          <>
            <p style={{ margin: 0, color: "var(--era-text-secondary)", fontSize: "var(--era-text-sm)", lineHeight: 1.45 }}>
              Правильных ответов нет. Сами ответы и заметки видишь только ты. Итоговые показатели может видеть команда ЭРА, это отключается в «Мой вектор» → «Данные и приватность».
            </p>
            <button type="button" className="era-btn-primary" disabled={busy} onClick={() => void begin()}>Понятно, начать</button>
          </>
        ) : (
          <div key={step} className="era-test-question" style={{ display: "grid", gap: "0.7rem" }}>
            {question ? (
              <>
                <strong ref={(node) => { focusTarget.current = node; }} tabIndex={-1} style={{ lineHeight: 1.4, outline: "none" }}>{question.text}</strong>
                <div role="group" aria-label="Варианты ответа" style={{ display: "grid", gap: "0.45rem" }}>
                  {question.options.map((option) => {
                    const chosen = session?.answers[question.code] === option.value;
                    return (
                      <button key={option.value} type="button" aria-pressed={chosen} disabled={busy} onClick={() => answer(option.value)} style={{ minHeight: 46, textAlign: "left", borderColor: chosen ? "var(--era-primary)" : undefined }}>
                        {option.label}
                      </button>
                    );
                  })}
                </div>
              </>
            ) : (
              <button type="button" className="era-btn-primary" ref={(node) => { focusTarget.current = node; }} disabled={busy} onClick={() => void finish()}>Узнать результат</button>
            )}
            <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: "0.5rem" }}>
              {position > 1 ? <button type="button" className="era-btn-ghost" disabled={busy} onClick={() => void back()} style={{ minHeight: 44 }}>← Предыдущий</button> : <span />}
              <button type="button" className="era-btn-ghost" onClick={() => postpone(true)} style={{ minHeight: 44 }}>Позже</button>
            </div>
          </div>
        )}

        {path.fits.length > 0 && (
          <div style={{ borderTop: "1px solid var(--era-border)", paddingTop: "0.8rem", display: "grid", gap: "0.5rem" }}>
            <span style={{ color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>По твоим интересам ближе всего</span>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
              {path.fits.map((kind) => <button key={kind} type="button" onClick={() => onOpenContribution(kind)} style={{ minHeight: 44 }}>{FIT_LABELS[kind]} →</button>)}
            </div>
          </div>
        )}
      </section>
    </Card>
  );
}
