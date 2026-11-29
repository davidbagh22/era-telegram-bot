import { devices, expect, test, type Page } from "@playwright/test";

// iPhone WebKit: every admin page must scroll until its last element sits fully
// above the fixed bottom nav, and every task form field must carry a visible label.
test.use({ ...devices["iPhone 13"] });

const ADMIN_TELEGRAM_ID = 900003;
const TABS = ["Главная", "Рассылки", "События", "Задачи", "Аналитика"] as const;

async function enterAdmin(page: Page) {
  await page.goto(`/app/?devTelegramId=${ADMIN_TELEGRAM_ID}`);
  await page.getByRole("navigation", { name: "Основная навигация" }).getByRole("button", { name: "Я", exact: true }).click();
  await page.getByRole("button", { name: /Управление ЭРА/ }).click();
  await expect(page.getByRole("navigation", { name: "Разделы управления ЭРА" })).toBeVisible();
}

// Admin sections load data after the nav is visible, so the page keeps growing;
// scroll to the end until the document height stops changing, then measure.
async function scrollToSettledEnd(page: Page) {
  await page.waitForLoadState("networkidle");
  return page.evaluate(async () => {
    const frame = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    let previousHeight = -1;
    for (let attempt = 0; attempt < 40; attempt += 1) {
      window.scrollTo(0, document.documentElement.scrollHeight);
      await frame();
      await new Promise((resolve) => setTimeout(resolve, 150));
      const height = document.documentElement.scrollHeight;
      if (height === previousHeight) break;
      previousHeight = height;
    }
    window.scrollTo(0, document.documentElement.scrollHeight);
    await frame();

    const nav = document.querySelector('nav[aria-label="Разделы управления ЭРА"]')!.getBoundingClientRect();
    const content = document.querySelector("[data-admin-content]")!;
    let lowest = 0;
    let node: Element | null = content.lastElementChild;
    while (node) {
      const rect = node.getBoundingClientRect();
      const collapsed = node.parentElement?.closest("details:not([open])") && node.tagName !== "SUMMARY" && !node.closest("summary");
      if (rect.height > 0 && !collapsed) lowest = Math.max(lowest, rect.bottom);
      node = node.lastElementChild;
    }
    const scrolledToEnd = Math.ceil(window.scrollY + window.innerHeight) >= document.documentElement.scrollHeight - 1;
    return { navTop: nav.top, lowest, scrolledToEnd };
  });
}

test("admin pages scroll fully above the fixed bottom nav on iPhone WebKit", async ({ page, browserName }) => {
  expect(browserName).toBe("webkit");
  await enterAdmin(page);
  const nav = page.getByRole("navigation", { name: "Разделы управления ЭРА" });

  for (const label of TABS) {
    await nav.getByRole("button", { name: label, exact: true }).click();
    const result = await scrollToSettledEnd(page);
    expect(result.scrolledToEnd, `${label}: page did not reach its end`).toBe(true);
    expect(result.lowest, `${label}: last element is hidden under the nav`).toBeLessThanOrEqual(result.navTop - 4);
  }

  await nav.getByRole("button", { name: "Задачи", exact: true }).click();
  await page.getByRole("button", { name: /Создать задание/ }).click();
  await page.getByRole("button", { name: "Новая открытая задача" }).click();
  await expect(page.getByLabel("Название")).toBeVisible();
  const form = await scrollToSettledEnd(page);
  expect(form.lowest, "task form: last element is hidden under the nav").toBeLessThanOrEqual(form.navTop - 4);
});

test("open task form fields all have visible labels and stay inside the card on iPhone WebKit", async ({ page }) => {
  await enterAdmin(page);
  await page.getByRole("navigation", { name: "Разделы управления ЭРА" }).getByRole("button", { name: "Задачи", exact: true }).click();
  await page.getByRole("button", { name: /Создать задание/ }).click();
  await page.getByRole("button", { name: "Новая открытая задача" }).click();
  await expect(page.getByLabel("Название")).toBeVisible();

  const report = await page.evaluate(() => {
    const form = document.querySelector("form") ?? document.querySelector("[data-admin-content]")!;
    const card = (form.closest(".era-card") ?? form) as HTMLElement;
    const cardRect = card.getBoundingClientRect();
    const fields = Array.from(form.querySelectorAll<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>("input, textarea, select"))
      .filter((el) => el.type !== "hidden" && el.offsetParent !== null);
    return fields.map((el) => {
      const rect = el.getBoundingClientRect();
      const visibleLabel = Array.from(el.labels ?? []).some((label) => (label.textContent ?? "").trim().length > 0);
      return {
        name: el.getAttribute("name") ?? el.getAttribute("placeholder") ?? el.type,
        visibleLabel,
        insideCard: rect.left >= cardRect.left - 0.5 && rect.right <= cardRect.right + 0.5,
      };
    });
  });
  expect(report.length).toBeGreaterThanOrEqual(4);
  for (const field of report) {
    expect(field.visibleLabel, `field "${field.name}" has no visible label`).toBe(true);
    expect(field.insideCard, `field "${field.name}" overflows the card`).toBe(true);
  }
});
