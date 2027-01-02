import { expect, test, type Page } from "@playwright/test";

const PARTICIPANT_TELEGRAM_ID = 900001;

async function openVector(page: Page) {
  await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}`);
  await page.getByRole("button", { name: /Интересы и направление роста/ }).click();
  const consent = page.getByRole("button", { name: "Понятно, продолжить" });
  const vectorHeading = page.getByRole("heading", { name: "Мой вектор", exact: true });
  await expect(consent.or(vectorHeading)).toBeVisible();
  if (await consent.isVisible().catch(() => false)) await consent.click();
  await expect(vectorHeading).toBeVisible();
}

async function openCurrentCheckin(page: Page) {
  await page.getByRole("button", {
    name: /Посмотрим, что изменилось|Посмотреть результат месяца|Отметиться за этот месяц|Начать отметку|3 минуты — и карта снова станет твоей/,
  }).click();
}

async function currentSurface(page: Page): Promise<"question" | "context" | "result"> {
  const answer = page.getByRole("button", { name: "Скорее да", exact: true });
  const context = page.getByRole("heading", { name: "Контекст месяца" });
  const result = page.getByText("ТВОЙ ФОКУС МЕСЯЦА");

  await expect(answer.or(context).or(result)).toBeVisible();
  if (await result.isVisible().catch(() => false)) return "result";
  if (await context.isVisible().catch(() => false)) return "context";
  return "question";
}

async function answerAndWaitForAdvance(page: Page) {
  const counter = page.getByText(/\d+ из \d+ · ещё около/);
  const before = await counter.textContent();
  const saved = page.waitForResponse((response) =>
    response.request().method() === "PATCH" &&
    response.url().includes("/api/v1/development/checkin/current/answers"));
  await page.getByRole("button", { name: "Скорее да", exact: true }).click();
  expect((await saved).status()).toBe(200);
  // A response alone does not mean React has advanced. In particular the last
  // answer removes the answer buttons, so never queue another click on them.
  await expect.poll(async () => {
    if (await page.getByRole("heading", { name: "Контекст месяца" }).isVisible()) return true;
    if (await page.getByText("ТВОЙ ФОКУС МЕСЯЦА").isVisible()) return true;
    return (await counter.textContent({ timeout: 500 }).catch(() => before)) !== before;
  }).toBe(true);
}

async function finishRemainingQuestions(page: Page): Promise<"context" | "result"> {
  for (let index = 0; index < 16; index += 1) {
    const surface = await currentSurface(page);
    if (surface === "context" || surface === "result") return surface;
    await answerAndWaitForAdvance(page);
  }
  throw new Error("Check-in did not reach context/result within the expected question limit");
}

function answeredCount(text: string | null): number {
  const match = text?.match(/^(\d+)\s+из\s+\d+/);
  return match ? Number(match[1]) : 0;
}

test("monthly check-in resumes from server answers and produces one focus", async ({ page }) => {
  await openVector(page);
  await openCurrentCheckin(page);

  if (!(await page.getByText("ТВОЙ ФОКУС МЕСЯЦА").isVisible().catch(() => false))) {
    for (let index = 0; index < 2; index += 1) {
      const surface = await currentSurface(page);
      if (surface !== "question") break;
      await answerAndWaitForAdvance(page);
    }

    const surfaceBeforeLeave = await currentSurface(page);
    let savedAnswered = 0;
    if (surfaceBeforeLeave === "question") {
      const counter = page.getByText(/\d+ из \d+ · ещё около/);
      savedAnswered = answeredCount(await counter.textContent());
      expect(savedAnswered).toBeGreaterThan(0);
    }

    const continueLater = page.getByRole("button", { name: "Продолжить позже", exact: true });
    if (await continueLater.isVisible().catch(() => false)) await continueLater.click();

    // Reopen the Mini App from scratch. This is the actual product contract:
    // answers are restored from the backend rather than from local React state.
    await openVector(page);
    await openCurrentCheckin(page);

    const resumedSurface = await currentSurface(page);
    if (surfaceBeforeLeave === "question" && resumedSurface === "question") {
      const resumedCounter = page.getByText(/\d+ из \d+ · ещё около/);
      const resumedAnswered = answeredCount(await resumedCounter.textContent());
      expect(resumedAnswered).toBeGreaterThanOrEqual(savedAnswered);
      expect(resumedAnswered).toBeGreaterThan(0);
    } else if (surfaceBeforeLeave === "context") {
      expect(["context", "result"]).toContain(resumedSurface);
    }

    const finalSurface = resumedSurface === "result" ? "result" : await finishRemainingQuestions(page);

    if (finalSurface === "context") {
      const study = page.getByRole("button", { name: "учёба", exact: true });
      await study.click();
      await expect(study).toHaveAttribute("aria-pressed", "true");
      await study.click();
      await expect(study).toHaveAttribute("aria-pressed", "false");
      await study.click();
      await page.getByRole("button", { name: "работа", exact: true }).click();
      await page.getByRole("button", { name: "семья", exact: true }).click();
      await page.getByRole("button", { name: "уверенность", exact: true }).click();
      const finish = page.getByRole("button", { name: "Получить мой результат", exact: true });
      await finish.scrollIntoViewIfNeeded();
      await expect(finish).toBeInViewport();
      await finish.click();
    }
  }

  await expect(page.getByText("ТВОЙ ФОКУС МЕСЯЦА")).toBeVisible();
  await expect(page.getByRole("button", { name: "Почему?", exact: true })).toBeVisible();
  await expect(page.getByText("Администратор эту заметку не видит.")).toBeVisible();
});
