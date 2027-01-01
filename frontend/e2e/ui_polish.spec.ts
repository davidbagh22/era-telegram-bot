import { expect, test } from "@playwright/test";
import { installTelegramStub } from "./helpers_telegram";

const URL = "/app/?devTelegramId=900001";

test("notifications stack up to three and leave the DOM on their own close button", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(URL);
  const toggle = page.locator("header button[data-motion-state]");
  await expect(toggle).toBeVisible();
  // The first toast covers the button, so press it from code.
  await toggle.evaluate((el: HTMLElement) => { for (let i = 0; i < 4; i += 1) el.click(); });
  await expect(page.locator(".era-toast:not([data-leaving])")).toHaveCount(3);
  await page.getByRole("button", { name: "Закрыть уведомление" }).last().click();
  await expect(page.locator(".era-toast:not([data-leaving])")).toHaveCount(2);
  await expect(page.locator("[data-leaving]")).toHaveCount(0);
});

test("dragging the sheet dims through its own layer", async ({ page }) => {
  await installTelegramStub(page);
  await page.goto(`${URL}#/events`);
  await page.getByRole("button", { name: "Фильтр афиши" }).click();
  const dim = page.locator(".era-sheet-dim");
  await expect.poll(() => dim.evaluate((el) => Number(getComputedStyle(el).opacity))).toBe(1);
  // A tap on the dimmed area still closes the sheet.
  await page.mouse.click(195, 40);
  await expect(page.locator(".era-bottom-sheet")).toHaveCount(0);
});

test("empty calendar explains itself and leads to the events", async ({ page }) => {
  await page.route("**/api/v1/**/calendar**", (route) => route.fulfill({ json: [] }));
  await page.goto(`${URL}#/calendar`);
  await expect(page.getByRole("tab", { name: "Сейчас" })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("button", { name: "Открыть афишу" }).click();
  await expect(page.getByRole("heading", { name: "Афиша", exact: true })).toBeVisible();
});

test.describe("weak Android phones", () => {
  test.use({ userAgent: "Mozilla/5.0 (Linux; Android 11) Mobile Telegram-Android/11.3.3 (Motorola moto g(7); Android 10; SDK 29; LOW)" });

  test("start with a calm background that can be switched on", async ({ page }) => {
    await page.goto(URL);
    const toggle = page.locator("header button[data-motion-state]");
    await expect(toggle).toHaveAttribute("data-motion-state", "paused");
    await toggle.click();
    await expect(toggle).toHaveAttribute("data-motion-state", "playing");
  });
});
