import { expect, test } from "@playwright/test";

const ADMIN_TELEGRAM_ID = 900003;

async function enterAdmin(page: import("@playwright/test").Page) {
  await page.goto(`/app/?devTelegramId=${ADMIN_TELEGRAM_ID}`);
  await page.getByRole("navigation", { name: "Основная навигация" }).getByRole("button", { name: "Я", exact: true }).click();
  await page.getByRole("button", { name: /Управление ЭРА/ }).click();
  await expect(page.getByRole("navigation", { name: "Разделы управления ЭРА" })).toBeVisible();
}

test("admin has 5 permanent bottom tabs, Режим участника, All Tools search, Mini App Editor, Leaders Tasks, and 4-block Analytics", async ({ page }) => {
  await enterAdmin(page);

  const nav = page.getByRole("navigation", { name: "Разделы управления ЭРА" });
  for (const label of ["Главная", "Рассылки", "События", "Задачи", "Аналитика"]) {
    await expect(nav.getByRole("button", { name: label, exact: true })).toBeVisible();
  }
  await expect(page.getByRole("button", { name: "Режим участника", exact: true })).toBeVisible();

  // Check 320px and 430px have zero horizontal overflow on 5-tab bar
  for (const width of [320, 430]) {
    await page.setViewportSize({ width, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }

  // All Tools search
  await page.getByRole("button", { name: /Все инструменты/ }).click();
  await expect(page.getByRole("heading", { name: "Все инструменты" })).toBeVisible();
  await page.getByLabel("Поиск инструментов").fill("Должности");
  await expect(page.getByRole("button", { name: /Должности/ })).toBeVisible();

  // Back to Home -> Mini App Editor
  await nav.getByRole("button", { name: "Главная", exact: true }).click();
  await page.getByRole("button", { name: /Редактировать Мини-апп/ }).click();
  await expect(page.getByRole("heading", { name: "Редактировать Мини-апп" })).toBeVisible();
  await page.getByRole("button", { name: /Орбита \(главный экран\)/ }).click();
  await expect(page.getByText("Предпросмотр глазами участника")).toBeVisible();

  // Tasks -> Leaders tab
  await nav.getByRole("button", { name: "Задачи", exact: true }).click();
  await page.getByRole("button", { name: /Дать задачу · Лидерам/ }).click();
  await expect(page.getByRole("heading", { name: "Задания лидерам" })).toBeVisible();
  await page.getByRole("button", { name: /Дать задачу лидерам/ }).click();
  await expect(page.getByText("Новое задание лидерам")).toBeVisible();
  await expect(page.getByRole("button", { name: "Сегодня", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Завтра", exact: true })).toBeVisible();

  // Broadcasts tab
  await nav.getByRole("button", { name: "Рассылки", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Рассылки" })).toBeVisible();
  await expect(page.getByRole("button", { name: "История и запланированные" })).toBeVisible();

  // Analytics tab (4 blocks + preserved existing analytics)
  await nav.getByRole("button", { name: "Аналитика", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Аналитика" })).toBeVisible();
  await expect(page.getByRole("button", { name: "7 дней", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "30 дней", exact: true })).toBeVisible();
  await expect(page.getByText("Сообщество", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Задания и лидеры", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "ЭРА одним взглядом" })).toBeVisible();
});
