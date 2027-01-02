import { expect, test } from "@playwright/test";

// A participant no other spec logs in as for the vector tests.
const PARTICIPANT = 900019;

test("«Мой вектор» questions are answered right on the Я screen and light up a planet", async ({ page }) => {
  await page.goto(`/app/?devTelegramId=${PARTICIPANT}#/profile`);
  const card = page.getByRole("region", { name: "Мои тесты" });
  await expect(card.getByRole("img", { name: "Пройдено тестов: 0 из 5" })).toBeVisible();
  await card.getByRole("button", { name: "Понятно, начать" }).click();
  await expect(card.getByText("Вопрос 1 из 5")).toBeVisible();

  const answers = card.getByRole("group", { name: "Варианты ответа" }).getByRole("button");
  await page.waitForTimeout(350);
  await answers.first().click();
  await expect(card.getByText("Вопрос 2 из 5")).toBeVisible();
  await card.getByRole("button", { name: "← Предыдущий" }).click();
  await expect(answers.first()).toHaveAttribute("aria-pressed", "true");
  await page.waitForTimeout(350);
  await answers.nth(1).click();

  // Leaving and coming back continues from the same question.
  await page.reload();
  await expect(card.getByText("Вопрос 2 из 5")).toBeVisible();
  for (let question = 2; question <= 5; question += 1) {
    await expect(card.getByText(`Вопрос ${question} из 5`)).toBeVisible();
    await page.waitForTimeout(350); // the card ignores an accidental double tap
    await answers.first().click();
  }
  await card.getByRole("button", { name: "Узнать результат" }).click();

  await expect(card.getByRole("heading", { name: "Тест пройден!" })).toBeVisible();
  await expect(card.getByRole("img", { name: "Пройдено тестов: 1 из 5" })).toBeVisible();
  await card.getByRole("button", { name: /^Дальше:/ }).click();
  await expect(card.getByText(/^Вопрос 1 из/)).toBeVisible();

  // The finished test is part of the participant's own history.
  await page.getByRole("button", { name: /^Мой вклад и история/ }).click();
  await expect(page.getByText("Тест «Как мне сейчас?»")).toBeVisible();
  await page.getByRole("button", { name: "← Назад" }).click();

  await page.getByRole("button", { name: /^Мой вектор/ }).click();
  await expect(page.getByRole("heading", { name: "Мой вектор", exact: true })).toBeVisible();
  await page.getByRole("button", { name: /^Все тесты/ }).click();
  await expect(page.getByRole("heading", { name: "Все исследования" })).toBeVisible();
});

test("interests from the tests point to a kind of contribution; «Позже» folds the card", async ({ page }) => {
  await page.route("**/api/v1/development/test-path", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), fits: ["volunteer", "projects"] } });
  });
  await page.goto("/app/?devTelegramId=900001#/profile");
  const card = page.getByRole("region", { name: "Мои тесты" });
  await expect(card.getByRole("button", { name: "Волонтёрство →" })).toBeVisible();

  await page.getByRole("button", { name: /^Мой вклад и история/ }).click();
  await expect(page.getByRole("button", { name: /Волонтёрство.*Тебе подходит/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /Задачи.*Тебе подходит/ })).toHaveCount(0);
  await page.getByRole("button", { name: "← Назад" }).click();

  // Other scenarios share this participant: consent may already be given.
  const consent = card.getByRole("button", { name: "Понятно, начать" });
  const answers = card.getByRole("group", { name: "Варианты ответа" });
  await expect(consent.or(answers)).toBeVisible();
  if (await consent.isVisible()) await consent.click();
  await card.getByRole("button", { name: "Позже" }).click();
  await expect(card.getByRole("group", { name: "Варианты ответа" })).toHaveCount(0);
  await card.getByRole("button", { name: /^(Начать|Продолжить)$/ }).click();
  await expect(card.getByRole("group", { name: "Варианты ответа" })).toBeVisible();
});
