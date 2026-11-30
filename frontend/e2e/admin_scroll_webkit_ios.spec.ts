import { devices, expect, test, type Page } from "@playwright/test";
import { installTelegramStub } from "./helpers_telegram";

// iPhone WebKit: every admin section (and its sub-pages) must scroll until its
// last element sits fully above the fixed bottom nav, and every task form field
// must carry a visible label.
test.use({ ...devices["iPhone 13"] });

const ADMIN_TELEGRAM_ID = 900003;
const TABS = ["Аналитика", "События", "Рассылки", "Люди"] as const;
const WIDTHS = [320, 360, 390] as const;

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
    const overflow = document.documentElement.scrollWidth - window.innerWidth;
    return { navTop: nav.top, navBottom: nav.bottom, lowest, scrolledToEnd, overflow, viewport: window.innerHeight };
  });
}

async function expectClear(page: Page, label: string) {
  const result = await scrollToSettledEnd(page);
  expect(result.scrolledToEnd, `${label}: page did not reach its end`).toBe(true);
  expect(result.lowest, `${label}: last element is hidden under the nav`).toBeLessThanOrEqual(result.navTop - 4);
  expect(result.navBottom, `${label}: nav is below the viewport`).toBeLessThanOrEqual(result.viewport);
  expect(result.overflow, `${label}: horizontal overflow`).toBeLessThanOrEqual(1);
}

for (const width of WIDTHS) {
  test(`every admin section and sub-page scrolls fully above the nav at ${width}px on iPhone WebKit`, async ({ page, browserName }) => {
    expect(browserName).toBe("webkit");
    await page.setViewportSize({ width, height: 700 });
    await enterAdmin(page);
    const nav = page.getByRole("navigation", { name: "Разделы управления ЭРА" });

    for (const label of TABS) {
      await nav.getByRole("button", { name: label, exact: true }).click();
      await expectClear(page, `${label} @${width}`);
    }

    await nav.getByRole("button", { name: "Аналитика", exact: true }).click();
    await page.getByRole("button", { name: /Все инструменты/ }).click();
    await expectClear(page, `Все инструменты @${width}`);

    await nav.getByRole("button", { name: "События", exact: true }).click();
    await page.getByRole("button", { name: /Мероприятия и участники/ }).click();
    await expectClear(page, `События → Мероприятия и участники @${width}`);

    await nav.getByRole("button", { name: "Рассылки", exact: true }).click();
    await page.getByRole("button", { name: "Написать рассылку", exact: true }).click();
    await expectClear(page, `Рассылки → Написать @${width}`);

    await nav.getByRole("button", { name: "Люди", exact: true }).click();
    await page.getByRole("button", { name: "＋ Дать задачу" }).click();
    await expect(page.getByLabel("Название")).toBeVisible();
    await expectClear(page, `Люди → Дать задачу @${width}`);
  });
}

test("open task form fields all have visible labels and stay inside the card on iPhone WebKit", async ({ page }) => {
  await enterAdmin(page);
  await page.getByRole("navigation", { name: "Разделы управления ЭРА" }).getByRole("button", { name: "Люди", exact: true }).click();
  await page.getByRole("button", { name: "＋ Дать задачу" }).click();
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

test("collapsed Telegram sheet lifts the nav by the hidden bottom area", async ({ page }) => {
  await installTelegramStub(page);
  await enterAdmin(page);
  const geometry = await page.evaluate(async () => {
    const emit = (window as unknown as { __tgEmit: (name: string, patch?: Record<string, unknown>) => void }).__tgEmit;
    emit("viewportChanged", { isExpanded: false, viewportStableHeight: window.innerHeight - 200 });
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const nav = document.querySelector('nav[aria-label="Разделы управления ЭРА"]')!.getBoundingClientRect();
    return {
      hidden: getComputedStyle(document.documentElement).getPropertyValue("--era-tg-hidden-bottom").trim(),
      navBottomGap: window.innerHeight - nav.bottom,
    };
  });
  expect(geometry.hidden).toBe("200px");
  expect(geometry.navBottomGap).toBeGreaterThanOrEqual(200);

  const expanded = await page.evaluate(async () => {
    const emit = (window as unknown as { __tgEmit: (name: string, patch?: Record<string, unknown>) => void }).__tgEmit;
    emit("viewportChanged", { isExpanded: true, viewportStableHeight: window.innerHeight });
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    return getComputedStyle(document.documentElement).getPropertyValue("--era-tg-hidden-bottom").trim();
  });
  expect(expanded).toBe("0px");
});
