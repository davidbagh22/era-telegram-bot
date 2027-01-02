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
  await answers.first().click();
  await expect(card.getByText("Вопрос 2 из 5")).toBeVisible();

  // Leaving and coming back continues from the same question.
  await page.reload();
  await expect(card.getByText("Вопрос 2 из 5")).toBeVisible();
  for (let question = 2; question <= 5; question += 1) {
    await expect(card.getByText(`Вопрос ${question} из 5`)).toBeVisible();
    await answers.first().click();
  }

  await expect(card.getByRole("heading", { name: "Тест пройден!" })).toBeVisible();
  await expect(card.getByRole("img", { name: "Пройдено тестов: 1 из 5" })).toBeVisible();
  await card.getByRole("button", { name: /^Дальше:/ }).click();
  await expect(card.getByText(/^Вопрос 1 из/)).toBeVisible();

  await page.getByRole("button", { name: /^Мой вектор/ }).click();
  await expect(page.getByRole("heading", { name: "Мой вектор", exact: true })).toBeVisible();
  await page.getByRole("button", { name: /^Все тесты/ }).click();
  await expect(page.getByRole("heading", { name: "Все исследования" })).toBeVisible();
});
