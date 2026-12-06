import { expect, type Page } from "@playwright/test";

/** Open События → Создать and land on the one-screen form (or wizard). */
export async function openAdminEventCreate(page: Page) {
  await page.goto("/app/?devTelegramId=900003");
  await page.getByRole("navigation", { name: "Основная навигация" }).getByRole("button", { name: "Я", exact: true }).click();
  await page.getByRole("button", { name: /Управление ЭРА/ }).click();
  await page.getByRole("navigation", { name: "Разделы управления ЭРА" }).getByRole("button", { name: "События", exact: true }).click();
  // exact: hub label is «＋ Создать»; chooser uses «＋ Создать мероприятие».
  await page.getByRole("button", { name: "＋ Создать", exact: true }).click();
}

/**
 * After hub Создать, either the blank form auto-opens (no drafts) or the
 * chooser appears (prior drafts in the shared CI DB). Ensure the form is up.
 */
export async function ensureEventEditorForm(page: Page) {
  const form = page.getByTestId("event-editor-form");
  const start = page.getByRole("button", { name: "＋ Создать мероприятие", exact: true });
  await Promise.race([
    form.waitFor({ state: "visible", timeout: 15_000 }),
    start.waitFor({ state: "visible", timeout: 15_000 }),
  ]).catch(() => undefined);
  if (await form.isVisible().catch(() => false)) return form;
  await expect(start).toBeVisible({ timeout: 5_000 });
  await start.click();
  await expect(form).toBeVisible();
  return form;
}

/** Open the detailed constructor from create (chooser Ещё or form Ещё). */
export async function openEventWizard(page: Page) {
  await openAdminEventCreate(page);
  const form = page.getByTestId("event-editor-form");
  const wizardBtn = page.getByRole("button", { name: "Открыть подробный конструктор" });
  // Prefer chooser Ещё when drafts exist (form not mounted yet).
  if (!(await form.isVisible().catch(() => false))) {
    const chooserMore = page.locator("details").filter({ has: wizardBtn }).locator("summary").filter({ hasText: "Ещё" });
    if (await chooserMore.isVisible().catch(() => false)) {
      await chooserMore.click();
      await wizardBtn.click();
      return;
    }
    await ensureEventEditorForm(page);
  }
  await form.locator("summary").filter({ hasText: "Ещё" }).click();
  await wizardBtn.click();
}
