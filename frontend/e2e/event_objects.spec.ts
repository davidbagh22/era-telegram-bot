import { expect, test, type Page } from "@playwright/test";
import { installTelegramStub } from "./helpers_telegram";

const TITLES = ["Турнир по волейболу", "Экскурсия в Гарни", "Курс языка", "Просто событие"];

async function openFeed(page: Page) {
  await installTelegramStub(page);
  const events = TITLES.map((title, i) => ({
    id: 700 + i, title, event_date: `2027-02-1${i}`, event_time: "18:00", end_time: null, status: "registration_open",
  }));
  await page.route((url) => url.pathname === "/api/v1/events" && url.searchParams.has("scope"),
    (route) => route.fulfill({ json: events }));
  await page.goto("/app/?devTelegramId=900001#/events");
  await expect(page.locator(".era-event-object img")).toHaveCount(TITLES.length);
}

const swaying = (page: Page) => page.evaluate(() =>
  document.getAnimations().filter((a) => (a as CSSAnimation).animationName === "era-object-sway").length);

test.describe("3D objects in Афиша", () => {
  test("object follows the event theme, loads, and never covers the title", async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 760 });
    await openFeed(page);
    const images = page.locator(".era-event-object img");
    for (const [i, name] of ["cup", "pin", "book", "calendar"].entries()) {
      await expect(images.nth(i)).toHaveAttribute("src", new RegExp(`${name}[^/]*\\.webp|^data:image/webp`));
      await expect.poll(() => images.nth(i).evaluate((el: HTMLImageElement) => el.naturalWidth)).toBe(330);
    }
    await page.waitForTimeout(900);
    const gap = await page.locator(".era-typography-feed-card").first().evaluate((card) => {
      const text = document.createRange();
      text.selectNodeContents(card.querySelector("h3")!);
      return card.querySelector(".era-event-object")!.getBoundingClientRect().left - text.getBoundingClientRect().right;
    });
    expect(gap).toBeGreaterThanOrEqual(-6);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  });

  test("objects sway only while motion is allowed", async ({ page }) => {
    await openFeed(page);
    await expect.poll(() => swaying(page)).toBe(TITLES.length);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await expect.poll(() => swaying(page)).toBe(0);
  });

  test("a pressed card leans towards the finger and returns", async ({ page }) => {
    await openFeed(page);
    await page.waitForTimeout(900);
    const card = page.locator("button.era-card").first();
    const box = (await card.boundingBox())!;
    await page.mouse.move(box.x + 12, box.y + 12);
    await page.mouse.down();
    await expect(card).toHaveAttribute("data-tilt", "");
    await page.mouse.move(2, 2);
    await page.mouse.up();
    await expect(card).not.toHaveAttribute("data-tilt", "");
  });
});

test("event page leads with a big date and the title, without an emblem", async ({ page }) => {
  await installTelegramStub(page);
  await page.goto("/app/?devTelegramId=900001#/events");
  await page.locator(".era-typography-feed-card", { hasText: "E2E тестовое мероприятие" }).click();
  const hero = page.locator(".era-event-hero");
  await expect(hero.getByRole("heading", { name: "E2E тестовое мероприятие" })).toBeVisible();
  await expect(hero.locator(".era-event-hero__day")).toHaveText(/^\d{1,2}$/);
  await expect(hero).toContainText("18:00");
  await expect(page.locator(".era-event-object")).toHaveCount(0);
});

test("profile points roll up only after they have grown", async ({ page }) => {
  await installTelegramStub(page);
  await page.addInitScript(() => {
    const seen: string[] = ((window as unknown as { __points: string[] }).__points = []);
    new MutationObserver(() => {
      const text = document.querySelector("strong > span[aria-hidden] + .era-sr-only")?.previousElementSibling?.textContent;
      if (text && seen[seen.length - 1] !== text) seen.push(text);
    }).observe(document, { childList: true, subtree: true, characterData: true });
  });
  const values = async () => {
    await expect(page.getByText("баллов", { exact: true })).toBeVisible();
    await page.waitForTimeout(900);
    return page.evaluate(() => (window as unknown as { __points: string[] }).__points);
  };
  await page.goto("/app/?devTelegramId=900001#/profile");
  expect(await values()).toHaveLength(1);
  await page.evaluate(() => localStorage.setItem("era.points.seen", String(Number(localStorage.getItem("era.points.seen")) - 40)));
  await page.reload();
  expect((await values()).length).toBeGreaterThan(2);
  await page.reload();
  expect(await values()).toHaveLength(1);
});
