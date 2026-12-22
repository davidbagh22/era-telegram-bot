import { expect, test } from "@playwright/test";

const ADMIN_TELEGRAM_ID = 900003;

async function enterAdmin(page: import("@playwright/test").Page) {
  await page.goto(`/app/?devTelegramId=${ADMIN_TELEGRAM_ID}`);
  await page.getByRole("navigation", { name: "Основная навигация" }).getByRole("button", { name: "Я", exact: true }).click();
  await page.getByRole("button", { name: /Управление ЭРА/ }).click();
  await expect(page.getByRole("navigation", { name: "Разделы управления ЭРА" })).toBeVisible();
}

test("admin has 4 topic tabs, Режим участника, All Tools search, Mini App Editor, Leaders Tasks, and 4-block Analytics", async ({ page }) => {
  await enterAdmin(page);

  const nav = page.getByRole("navigation", { name: "Разделы управления ЭРА" });
  for (const label of ["Аналитика", "События", "Рассылки", "Люди", "Команда"]) {
    await expect(nav.getByRole("button", { name: label, exact: true })).toBeVisible();
  }
  await expect(nav.getByRole("button")).toHaveCount(5);
  await expect(page.getByRole("button", { name: "Режим участника", exact: true })).toBeVisible();

  // Check 320px and 430px have zero horizontal overflow on the 4-tab bar
  for (const width of [320, 430]) {
    await page.setViewportSize({ width, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }

  // All Tools search
  await page.getByRole("button", { name: /Все инструменты/ }).click();
  await expect(page.getByRole("heading", { name: "Все инструменты" })).toBeVisible();
  await page.getByLabel("Поиск инструментов").fill("Должности");
  await expect(page.getByRole("button", { name: /Должности/ })).toBeVisible();

  // Back to Аналитика -> Mini App Editor
  await nav.getByRole("button", { name: "Аналитика", exact: true }).click();
  await page.getByRole("button", { name: /Редактировать Мини-апп/ }).click();
  await expect(page.getByRole("heading", { name: "Редактировать Мини-апп" })).toBeVisible();
  await page.getByRole("button", { name: /Орбита \(главный экран\)/ }).click();
  await expect(page.getByText("Предпросмотр глазами участника")).toBeVisible();

  // Люди -> Задачи (leaders tasks)
  await nav.getByRole("button", { name: "Команда", exact: true }).click();
  await page.getByRole("button", { name: /^Задачи/ }).click();
  await page.getByRole("button", { name: /^Поручение лидеру Поручения в чат/ }).click();
  await expect(page.getByRole("heading", { name: "Поручения лидерам" })).toBeVisible();
  await page.getByRole("button", { name: /Поручение лидеру/ }).click();
  await expect(page.getByText("Новое поручение лидеру")).toBeVisible();
  await expect(page.getByRole("button", { name: "Сегодня", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Завтра", exact: true })).toBeVisible();

  // Broadcasts tab opens the compose form directly
  await nav.getByRole("button", { name: "Рассылки", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Написать рассылку" })).toBeVisible();
  await expect(page.getByRole("button", { name: "История", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Проверить и отправить" })).toBeVisible();

  // Analytics tab remembers the open Mini App editor; a second tap returns to the start page
  await nav.getByRole("button", { name: "Аналитика", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Редактировать Мини-апп" })).toBeVisible();
  await nav.getByRole("button", { name: "Аналитика", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Аналитика" })).toBeVisible();
  await expect(page.getByRole("button", { name: "7 дней", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "30 дней", exact: true })).toBeVisible();
  await expect(page.getByText("Сообщество", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Задания и лидеры", { exact: true }).first()).toBeVisible();
  await page.locator("summary", { hasText: "Подробная аналитика и отчёты" }).click();
  await expect(page.getByRole("heading", { name: "ЭРА одним взглядом" })).toBeVisible();
});

test("admin bottom nav, task form, and analytics stay contained and balanced across 320-430px viewports", async ({ page }) => {
  await enterAdmin(page);
  const nav = page.getByRole("navigation", { name: "Разделы управления ЭРА" });
  const tabs = ["Аналитика", "События", "Рассылки", "Люди", "Команда"] as const;

  for (const width of [320, 390, 430]) {
    await page.setViewportSize({ width, height: 844 });
    for (const label of tabs) {
      const btn = nav.getByRole("button", { name: label, exact: true });
      await btn.click();

      // Zero page horizontal overflow on every admin tab
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

      // Active button stays strictly inside the nav bar and never overflows viewport right edge
      const navBox = await nav.boundingBox();
      const btnBox = await btn.boundingBox();
      expect(navBox).not.toBeNull();
      expect(btnBox).not.toBeNull();
      expect(navBox!.x).toBeGreaterThanOrEqual(0);
      expect(navBox!.x + navBox!.width).toBeLessThanOrEqual(width + 0.5);
      expect(btnBox!.x).toBeGreaterThanOrEqual(navBox!.x - 0.5);
      expect(btnBox!.x + btnBox!.width).toBeLessThanOrEqual(navBox!.x + navBox!.width + 0.5);

      // Label text is not clipped horizontally
      const labelClipped = await btn.locator("span").evaluate((el) => el.scrollWidth > el.clientWidth + 1);
      expect(labelClipped).toBe(false);
    }
  }

  // Task creation form: explicit labels, inline chat destination chips, datetime-local contained inside card
  await page.setViewportSize({ width: 390, height: 844 });
  await nav.getByRole("button", { name: "Команда", exact: true }).click();
  await page.getByRole("button", { name: "＋ Дать задачу" }).click();
  await page.getByRole("button", { name: /Задание участнику/ }).click();

  await expect(page.getByLabel("Название")).toBeVisible();
  await expect(page.getByLabel("Описание")).toBeVisible();
  await expect(page.getByLabel("Срок")).toBeVisible();
  await expect(page.getByLabel("Нужно помощников")).toBeVisible();

  const leadersChip = page.getByRole("group", { name: "Чаты для объявления задачи" }).getByRole("button", { name: /Чат лидеров/ });
  await expect(leadersChip).toBeVisible();
  await expect(leadersChip).toHaveAttribute("aria-pressed", "false");
  await leadersChip.click();
  await expect(leadersChip).toHaveAttribute("aria-pressed", "true");

  const deadlineInput = page.getByLabel("Срок");
  const card = deadlineInput.locator("xpath=ancestor::div[contains(@class, 'era-card')]").first();
  const cardBox = await card.boundingBox();
  const inputBox = await deadlineInput.boundingBox();
  expect(cardBox).not.toBeNull();
  expect(inputBox).not.toBeNull();
  expect(inputBox!.x).toBeGreaterThanOrEqual(cardBox!.x);
  expect(inputBox!.x + inputBox!.width).toBeLessThanOrEqual(cardBox!.x + cardBox!.width + 0.5);

  // Analytics layout: symmetric 2x2 export grid, single consolidated explanation, collapsed diagnostics
  await nav.getByRole("button", { name: "Аналитика", exact: true }).click();
  await page.locator("summary", { hasText: "Подробная аналитика и отчёты" }).click();
  await expect(page.getByRole("heading", { name: "ЭРА одним взглядом" })).toBeVisible();
  const exportButtons = page.locator(".era-analytics-export-actions button");
  await expect(exportButtons).toHaveCount(4);
  const boxes = await Promise.all([0, 1, 2, 3].map((idx) => exportButtons.nth(idx).boundingBox()));
  for (const box of boxes) expect(box).not.toBeNull();
  expect(Math.abs(boxes[0]!.width - boxes[1]!.width)).toBeLessThanOrEqual(2);
  expect(Math.abs(boxes[2]!.width - boxes[3]!.width)).toBeLessThanOrEqual(2);
  expect(Math.abs(boxes[0]!.height - boxes[1]!.height)).toBeLessThanOrEqual(2);
  expect(Math.abs(boxes[2]!.height - boxes[3]!.height)).toBeLessThanOrEqual(2);

  await expect(page.locator(".analytics-kpis details")).toHaveCount(0);
  await expect(page.getByText("Как считаются показатели")).toBeVisible();
});
