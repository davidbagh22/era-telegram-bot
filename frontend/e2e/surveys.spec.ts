import { expect, test } from "@playwright/test";

const ADMIN_TELEGRAM_ID = 900003;
const PARTICIPANT_TELEGRAM_ID = 900001;

async function enterAdminWorkspace(page: import("@playwright/test").Page) {
  await page.goto(`/app/?devTelegramId=${ADMIN_TELEGRAM_ID}`);
  await page.getByRole("navigation", { name: "Основная навигация" }).getByRole("button", { name: "Я", exact: true }).click();
  await page.getByRole("button", { name: /Управление ЭРА/ }).click();
  await expect(page.getByText("Управление", { exact: true })).toBeVisible();
}

test("admin creates and sends a survey; the participant answers it and the admin sees the response", async ({ browser }) => {
  test.setTimeout(65_000);
  const adminContext = await browser.newContext();
  const adminPage = await adminContext.newPage();
  const participantContext = await browser.newContext();
  const participantPage = await participantContext.newPage();
  adminPage.setDefaultTimeout(8_000);
  participantPage.setDefaultTimeout(8_000);

  try {
    await enterAdminWorkspace(adminPage);
    await adminPage.getByRole("button", { name: /Все инструменты/ }).click();
    await adminPage.getByRole("button", { name: /^Опросы(?:\s|$)/ }).click();
    await adminPage.getByRole("button", { name: "+ Новый", exact: true }).click();

    const surveyTitle = `E2E Survey ${Date.now()}`;
    await adminPage.getByPlaceholder("Название").fill(surveyTitle);
    await adminPage.getByPlaceholder("Вопросы", { exact: true }).fill("Вопрос один?\nВопрос два?");
    await adminPage.getByRole("button", { name: "Создать опрос" }).click();

    const surveyCard = adminPage.locator(".era-card", { hasText: surveyTitle });
    await expect(surveyCard).toBeVisible();
    await surveyCard.getByRole("button", { name: "Отправить" }).click();
    await expect(surveyCard.getByText("Отправлен", { exact: true })).toBeVisible();

    await participantPage.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}#/surveys`);
    const participantCard = participantPage.locator(".era-card", { hasText: surveyTitle });
    await expect(participantCard).toBeVisible();
    await participantCard.getByRole("button", { name: "Выбрать", exact: true }).click();
    const textareas = participantCard.locator("textarea");
    await textareas.nth(0).fill("Ответ на первый вопрос");
    await textareas.nth(1).fill("Ответ на второй вопрос");
    await participantCard.getByRole("button", { name: "Сохранить выбор" }).click();
    await expect(participantCard.getByText("пройден")).toBeVisible();

    await enterAdminWorkspace(adminPage);
    await adminPage.getByRole("button", { name: /Все инструменты/ }).click();
    await adminPage.getByRole("button", { name: /^Опросы(?:\s|$)/ }).click();
    const refreshedCard = adminPage.locator(".era-card", { hasText: surveyTitle });
    await refreshedCard.getByRole("button", { name: /^Результаты/ }).click();
    // Individual responses are intentionally private behind disclosure rows.
    await refreshedCard.locator("details summary").first().click();
    await expect(refreshedCard.getByText("Ответ на первый вопрос")).toBeVisible();
  } finally {
    await adminContext.close().catch(() => {});
    await participantContext.close().catch(() => {});
  }
});
