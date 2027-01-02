import { expect, test, type Page } from "@playwright/test";
import { installTelegramStub } from "./helpers_telegram";

const PARTICIPANT_TELEGRAM_ID = 900001;
const CELL = /ЭРА на экран телефона/;

/** Adds the Bot API 8.0 home-screen methods to the shared Telegram double. */
async function openProfile(page: Page, status: string | null) {
  await installTelegramStub(page);
  await page.addInitScript((value) => {
    if (value === null) return; // client older than Bot API 8.0
    const w = window as unknown as {
      Telegram: { WebApp: Record<string, unknown> };
      __tgEmit: (name: string) => void;
    };
    w.Telegram.WebApp.checkHomeScreenStatus = (cb: (status: string) => void) => cb(value);
    w.Telegram.WebApp.addToHomeScreen = () => w.__tgEmit("homeScreenAdded");
  }, status);
  await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}`);
  await page.getByRole("button", { name: "Я", exact: true }).click();
  await expect(page.getByRole("button", { name: /Моё портфолио/ })).toBeVisible();
}

test("profile offers the ERA home-screen icon and hides the offer once added", async ({ page }) => {
  await openProfile(page, "missed");
  const cell = page.getByRole("button", { name: CELL });
  await cell.click();
  await expect(page.getByText("Иконка ЭРА на экране телефона")).toBeVisible();
  await expect(cell).toHaveCount(0);
});

for (const status of ["added", "unsupported", null]) {
  test(`no home-screen offer when Telegram reports ${status ?? "nothing (old client)"}`, async ({ page }) => {
    await openProfile(page, status);
    await expect(page.getByRole("button", { name: CELL })).toHaveCount(0);
  });
}
