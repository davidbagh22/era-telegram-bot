import { expect, test } from "@playwright/test";

const PARTICIPANT_TELEGRAM_ID = 900001;
const ADMIN_TELEGRAM_ID = 900003;

test("eraPath query opens Projects when Telegram provides no fragment", async ({ page }) => {
  await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}&eraPath=projects`);

  await expect(page.getByRole("heading", { name: "Проекты" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Предложить идею", exact: true })).toBeVisible();
  await expect(page.getByText("Открытые", { exact: true })).toBeVisible();
});

test("fresh Telegram eraPath overrides a stale cached hash", async ({ page }) => {
  await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}&eraPath=projects#/events`);

  await expect(page.getByRole("heading", { name: "Проекты" })).toBeVisible();
  await expect(page).toHaveURL(/#\/projects$/);
  await expect(page).not.toHaveURL(/eraPath=/);
});

test("eraPath admin opens the separate Admin workspace directly", async ({ page }) => {
  await page.goto(`/app/?devTelegramId=${ADMIN_TELEGRAM_ID}&eraPath=admin`);

  await expect(page.getByText("Управление", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { level: 1, name: "Аналитика" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Разделы управления ЭРА" })).toBeVisible();
  await expect(page).toHaveURL(/#\/admin$/);
});

test("legacy adminSection deep links land on the same function in the four-section admin", async ({ page }) => {
  const nav = page.getByRole("navigation", { name: "Разделы управления ЭРА" });
  const cases = [
    { section: "events", tab: "События", heading: "События" },
    { section: "create-event", tab: "События", heading: "Создать мероприятие" },
    { section: "broadcast", tab: "Рассылки", heading: "Написать рассылку" },
    { section: "applications", tab: "Люди", heading: "Заявки" },
    { section: "create-task", tab: "Команда", heading: "Задания участникам" },
    { section: "team-tasks", tab: "Команда", heading: "Поручения лидерам" },
    { section: "offices", tab: "Команда", heading: "Должности" },
    { section: "tasks", tab: "Команда", heading: "Команда" },
    { section: "people", tab: "Люди", heading: "Люди" },
    { section: "decisions", tab: "Аналитика", heading: "Пункты, требующие решения" },
  ] as const;
  for (const item of cases) {
    await page.goto(`/app/?devTelegramId=${ADMIN_TELEGRAM_ID}&eraPath=admin&adminSection=${item.section}`);
    await expect(nav.getByRole("button", { name: item.tab, exact: true }), item.section).toHaveAttribute("aria-current", "page");
    await expect(page.getByRole("heading", { name: item.heading }).first(), item.section).toBeVisible();
  }
});

test("#/tasks deep link opens the standalone Tasks screen directly", async ({ page }) => {
  await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}#/tasks`);

  await expect(page.getByRole("heading", { name: "Задания" })).toBeVisible();
  // Seed may include a published challenge for claim journeys — assert routing
  // only, not the empty-state copy (that was true only when no tasks existed).
  await expect(page.getByRole("button", { name: /Показать:/ })).toBeVisible();
  await expect(page).toHaveURL(/#\/tasks$/);
});

test("#/events deep link opens the Events tab", async ({ page }) => {
  await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}#/events`);

  await expect(page.getByRole("heading", { name: "Афиша", exact: true })).toBeVisible();
  await expect(page.getByText("E2E тестовое мероприятие")).toBeVisible();
});

test("#/opportunities deep link opens Opportunities on offers", async ({ page }) => {
  await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}#/opportunities`);

  await expect(page.getByRole("heading", { name: "Возможности" })).toBeVisible();
  // Partner offers are hidden by default (2026-12); the 1000-point certificate shows instead.
  await expect(page.getByRole("progressbar", { name: "Прогресс до сертификата" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Фильтры/ })).toHaveCount(0);
});

for (const hash of ["auctions", "rewards", "surveys"] as const) {
  test(`#/${hash} deep link keeps the legacy feature reachable`, async ({ page }) => {
    await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}#/${hash}`);
    await expect(page.getByRole("heading", { name: hash === "surveys" ? "Опросы" : "Возможности" })).toBeVisible();
  });
}

test("legacy community deep link resolves to the simplified Opportunities surface", async ({ page }) => {
  await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}#/community`);
  await expect(page.getByRole("heading", { name: "Возможности" })).toBeVisible();
  // Partner offers are hidden by default (2026-12); the 1000-point certificate shows instead.
  await expect(page.getByRole("progressbar", { name: "Прогресс до сертификата" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Фильтры/ })).toHaveCount(0);
});

test("bot buttons open the exact admin tool and the weekly report", async ({ page }) => {
  for (const [section, title] of [["attendance-proofs", "Фото-подтверждения участия"], ["career", "Письма и портфолио"],
    ["offers", "Возможности, награды и аукционы"], ["offices", "Должности"]]) {
    await page.goto(`/app/?devTelegramId=${ADMIN_TELEGRAM_ID}&eraPath=admin&adminSection=${section}`);
    await expect(page.getByRole("heading", { name: title }).first()).toBeVisible();
  }
  for (const section of ["events-activities", "broadcast-history", "tasks-review"]) {
    await page.goto(`/app/?devTelegramId=${ADMIN_TELEGRAM_ID}&eraPath=admin&adminSection=${section}`);
    await expect(page.locator("[data-admin-content]")).toHaveAttribute("data-admin-section",
      section === "events-activities" ? "events" : section === "tasks-review" ? "team" : "broadcasts");
  }
  await page.goto(`/app/?devTelegramId=${ADMIN_TELEGRAM_ID}&eraPath=pulse`);
  await expect(page.getByRole("heading", { name: "Пульс недели", level: 1 })).toBeVisible();
});
