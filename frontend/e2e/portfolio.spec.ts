import { expect, test } from "@playwright/test";

// Closes part of docs/FINAL_PRODUCTION_ACCEPTANCE.md item #266
// ("Portfolio upload/view/delete flow has no E2E coverage"). Upload and
// delete genuinely can't be driven by Playwright — both are Bot-only FSM
// flows that need a live Telegram client (see scripts/e2e_seed.py's own
// comment on the same gap for event-activity proof submission). *View*
// has no such excuse: it's a plain Mini App screen reading real DB state
// through the real API, so this proves that half of the flow instead of
// leaving it silently uncovered next to the two halves that are.
const PARTICIPANT_TELEGRAM_ID = 900001;
const CERTIFICATE_HOLDER_TELEGRAM_ID = 900011;

test("participant's achievements open; hidden badges stay out of view", async ({ page }) => {
  await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}`);

  const profileResponse = page.waitForResponse(
    (response) => /\/api\/v1\/profile(?:\?|$)/.test(response.url()) && response.status() === 200,
  );
  await page.getByRole("button", { name: "Я", exact: true }).click();
  const profile = (await (await profileResponse).json()) as { city: string; growth: { label: string } };
  const identity = page.getByTestId("profile-identity");
  await expect(identity).toBeVisible();
  if (profile.growth.label) {
    // Removing the old "Мой путь" card must also remove its residual stage label.
    await expect(identity).not.toContainText(profile.growth.label);
  }
  if (profile.city) {
    await expect(page.getByTestId("profile-location")).toHaveText(profile.city);
  } else {
    await expect(page.getByTestId("profile-location")).toHaveCount(0);
  }
  await page.getByRole("button", { name: /Мой вклад и история/ }).click();
  await expect(page.getByRole("heading", { name: "Мой вклад и опыт" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Мой путь", exact: true })).toHaveCount(0);
  await expect(page.getByText("этап пути", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "История участия" })).toBeVisible();

  // The redesigned Profile keeps achievements as a first-class cell and
  // opens them on their own screen instead of rendering the whole portfolio
  // in one long page. Verify both the navigation and the real awarded badge.
  // Badges are hidden by default since 2026-12 (FEATURE_BADGES=OFF); the
  // awarded badge stays in the data but is not shown among achievements, so
  // the empty cell leads to the place where the first one is earned.
  await expect(page.getByText("E2E Тестовый значок")).toHaveCount(0);
  await page.getByRole("button", { name: /Достижения.*Мой сертификат/ }).click();
  await expect(page).toHaveURL(/#\/opportunities/);
});

test("profile dashboard cells fit a narrow mobile viewport", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}`);
  await page.getByRole("button", { name: "Я", exact: true }).click();
  await page.getByRole("button", { name: /Мой вклад и история/ }).click();
  await expect(page.getByRole("heading", { name: "Мой вклад и опыт" })).toBeVisible();

  const cells = page.locator("section").filter({ has: page.getByRole("heading", { name: "Мой вклад и опыт" }) }).locator("button");
  await expect(cells).toHaveCount(6);
  for (const cell of await cells.all()) {
    await expect(cell).toBeVisible();
    const fits = await cell.evaluate((element) => {
      const rect = element.getBoundingClientRect();
      const label = element.querySelector("strong");
      return rect.left >= 0 && rect.right <= window.innerWidth + 1
        && element.scrollWidth <= element.clientWidth + 1
        && (!label || label.scrollWidth <= label.clientWidth + 1);
    });
    expect(fits).toBe(true);
  }

  await page.getByRole("button", { name: /Волонтёрство.*Помочь на событии/ }).click();
  await expect(page).toHaveURL(/#\/events/);
});

test("profile detail cards wrap long unbroken titles at 320px", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  // The readiness seed's certificate holder: certificates stay visible while
  // badges are hidden by default (2026-12).
  await page.goto(`/app/?devTelegramId=${CERTIFICATE_HOLDER_TELEGRAM_ID}`);
  await page.getByRole("button", { name: "Я", exact: true }).click();
  await page.getByRole("button", { name: /Мой вклад и история/ }).click();
  await page.getByRole("button", { name: /Достижения/ }).click();
  await expect(page.getByRole("heading", { name: "Достижения", exact: true })).toBeVisible();

  // Stress the actual detail-card layout without adding synthetic DB records.
  const card = page.locator("section .era-card").first();
  await expect(card).toBeVisible();
  await card.locator("strong").first().evaluate((title) => {
    title.textContent = "ОченьДлинноеНазваниеПодтверждённогоДостижения".repeat(12);
  });
  const fits = await card.evaluate((element) => {
    const rect = element.getBoundingClientRect();
    return rect.left >= -1 && rect.right <= window.innerWidth + 1
      && element.scrollWidth <= element.clientWidth + 1
      && document.documentElement.scrollWidth <= window.innerWidth + 1;
  });
  expect(fits).toBe(true);
});

test("the Я screen stays one short menu; rare things live in settings", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/app/?devTelegramId=${PARTICIPANT_TELEGRAM_ID}#/profile`);
  await expect(page.getByTestId("profile-points")).toBeVisible();
  for (const hidden of ["МОЙ ТЕМП", "Оформление", "Запросить удаление аккаунта", "Предложить в руководство"]) {
    await expect(page.getByText(hidden, { exact: true })).toHaveCount(0);
  }
  await page.getByRole("button", { name: /Настройки/ }).click();
  for (const moved of ["МОЙ ТЕМП", "Оформление", "Запросить удаление аккаунта", "Предложить в руководство"]) {
    await expect(page.getByText(moved, { exact: true })).toBeVisible();
  }
  await page.getByRole("button", { name: "← Назад" }).click();
  await page.getByTestId("profile-points").click();
  await expect(page.getByRole("heading", { name: "«Участник ЭРА»" })).toBeVisible();
});
