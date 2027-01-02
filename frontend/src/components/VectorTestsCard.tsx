import { useEffect, useState } from "react";
import {
  acceptDevelopmentConsent,
  completeAssessment,
  fetchTestPath,
  saveAssessmentAnswer,
  startAssessment,
} from "../api/development";
import { successHaptic } from "../telegram/webApp";
import type { AssessmentResult, TestPath } from "../types/development";
import { pluralRu } from "../utils/plural";
import { Card } from "./Card";
import { TestOrbit } from "./TestOrbit";
import { useToast } from "./Toast";

/**
 * «Мой вектор» questions right on the «Я» screen: one question at a time,
 * each answer is saved at once, so a participant can answer one and leave.
 */
export function VectorTestsCard({ onOpenVector }: { onOpenVector: () => void }) {
  const toast = useToast();
  const [path, setPath] = useState<TestPath | null>(null);
  const [sessionId, setSessionId] = useState<number | null>(null);
  const [result, setResult] = useState<AssessmentResult | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    // The card is an extra on this screen: if it cannot load, the menu stays usable.
    void fetchTestPath().then((value) => { if (active) setPath(value); }).catch(() => undefined);
    return () => { active = false; };
  }, []);

  if (!path || path.total === 0) return null;
  const next = path.next;

  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    try {
      await action();
    } catch {
      toast.show("Не сохранилось. Проверь соединение и попробуй ещё раз.", "error");
    } finally {
      setBusy(false);
    }
  }

  const begin = () => run(async () => {
    await acceptDevelopmentConsent(true);
    setPath(await fetchTestPath());
  });

  const finish = async (id: number) => {
    const completed = await completeAssessment(id);
    setSessionId(null);
    setResult(completed);
    successHaptic();
    setPath(await fetchTestPath());
  };

  const answer = (questionCode: string, value: number) => run(async () => {
    if (!next) return;
    const id = sessionId ?? (await startAssessment(next.code)).id;
    setSessionId(id);
    const session = await saveAssessmentAnswer(id, questionCode, value);
    const following = session.questions.find((item) => session.answers[item.code] === undefined);
    if (!following) {
      // Every answer is saved: a failed finish leaves the «Узнать результат» button.
      setPath((current) => current && { ...current, next: { ...next, answered_count: session.answered_count, question: null } });
      await finish(id);
      return;
    }
    setPath((current) => current && { ...current, next: { ...next, answered_count: session.answered_count, question: following } });
  });

  const openResult = () => run(async () => {
    if (next) await finish(sessionId ?? (await startAssessment(next.code)).id);
  });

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
    hint = `Вопрос ${Math.min(next.answered_count + 1, next.question_count)} из ${next.question_count}`;
  }

  return (
    <Card style={{ display: "grid", gap: "0.9rem" }}>
      <section aria-label="Мои тесты" style={{ display: "grid", gap: "0.9rem", minWidth: 0 }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.9rem" }}>
          <TestOrbit tests={path.tests} landed={result?.assessment_code} />
          <div style={{ minWidth: 0 }}>
            <h2 style={{ margin: 0, fontSize: "var(--era-text-lg)", lineHeight: 1.25, overflowWrap: "break-word" }}>{heading}</h2>
            <p role="status" style={{ margin: "0.3rem 0 0", color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>{hint}</p>
          </div>
        </div>

        {result ? (
          <div className="era-test-question" style={{ display: "grid", gap: "0.7rem" }}>
            <p style={{ margin: 0, lineHeight: 1.45 }}>{result.interpretation?.summary}</p>
            {(result.interpretation?.note ?? result.notice) && <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>{result.interpretation?.note ?? result.notice}</p>}
            <button type="button" className="era-btn-primary" onClick={() => (next ? setResult(null) : onOpenVector())}>
              {next ? `Дальше: ${next.title}` : "Открыть мой вектор"}
            </button>
          </div>
        ) : !next ? (
          <button type="button" className="era-btn-primary" onClick={onOpenVector}>Открыть мой вектор</button>
        ) : path.consent_required ? (
          <>
            <p style={{ margin: 0, color: "var(--era-text-secondary)", fontSize: "var(--era-text-sm)", lineHeight: 1.45 }}>
              Правильных ответов нет. Весь личный профиль видишь только ты, команда ЭРА получает лишь разрешённые итоговые показатели и динамику.
            </p>
            <button type="button" className="era-btn-primary" disabled={busy} onClick={() => void begin()}>Понятно, начать</button>
          </>
        ) : next.question ? (
          <div key={next.question.code} className="era-test-question" style={{ display: "grid", gap: "0.7rem" }}>
            <strong style={{ lineHeight: 1.4 }}>{next.question.text}</strong>
            <div role="group" aria-label="Варианты ответа" style={{ display: "grid", gap: "0.45rem" }}>
              {next.question.options.map((option) => (
                <button key={option.value} type="button" disabled={busy} onClick={() => void answer(next.question!.code, option.value)} style={{ minHeight: 46, textAlign: "left" }}>
                  {option.label}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <button type="button" className="era-btn-primary" disabled={busy} onClick={() => void openResult()}>Узнать результат</button>
        )}
      </section>
    </Card>
  );
}
