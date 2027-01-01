import { expect, test, type Page } from "@playwright/test";
import { installTelegramStub } from "./helpers_telegram";

const sheetTop = (page: Page) =>
  page.locator(".era-bottom-sheet").evaluate((el) => el.getBoundingClientRect().top);

async function openFilter(page: Page) {
  await page.getByRole("button", { name: "Фильтр афиши" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.waitForTimeout(500);
}

test("the sheet follows the finger, returns after a small pull and closes on a flick", async ({ page }) => {
  await installTelegramStub(page);
  await page.goto("/app/?devTelegramId=900001#/events");
  await openFilter(page);

  const rest = await sheetTop(page);
  const grab = { x: 195, y: rest + 20 };
  await page.mouse.move(grab.x, grab.y);
  await page.mouse.down();
  await page.mouse.move(grab.x, grab.y + 60);
  expect(await sheetTop(page)).toBeCloseTo(rest + 60, 0);
  // Pulling above the resting point meets resistance.
  await page.mouse.move(grab.x, grab.y - 100);
  const pulled = rest - (await sheetTop(page));
  expect(pulled).toBeGreaterThan(5);
  expect(pulled).toBeLessThan(70);
  await page.mouse.move(grab.x, grab.y + 30);
  await page.waitForTimeout(150); // no momentum left
  await page.mouse.up();
  await expect.poll(() => sheetTop(page)).toBeCloseTo(rest, 0);

  await page.mouse.move(grab.x, grab.y);
  await page.mouse.down();
  await page.mouse.move(grab.x, grab.y + 110, { steps: 4 });
  await page.mouse.up();
  await expect(page.locator(".era-bottom-sheet")).toHaveCount(0);

  // It opens again after a drag dismissal.
  await openFilter(page);
  expect(await sheetTop(page)).toBeCloseTo(rest, 0);
});

test("reduced motion opens and closes the sheet without travel", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await installTelegramStub(page);
  await page.goto("/app/?devTelegramId=900001#/events");
  await page.getByRole("button", { name: "Фильтр афиши" }).click();
  const box = await page.locator(".era-bottom-sheet").boundingBox();
  expect(Math.round(box!.y + box!.height)).toBe(844);
  await page.keyboard.press("Escape");
  await expect(page.locator(".era-bottom-sheet")).toHaveCount(0);
});
