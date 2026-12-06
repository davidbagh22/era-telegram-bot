import { expect, test } from "@playwright/test";
import { ensureEventEditorForm, openAdminEventCreate } from "./admin_event_create";

test("quick event with photo restores its draft and publishes through preview", async ({ page }) => {
  await openAdminEventCreate(page);
  const form = await ensureEventEditorForm(page);
  await form.getByLabel("Текст анонса").fill("E2E быстрый анонс\nПолный текст встречи без сокращений.");
  await form.getByLabel("Дата", { exact: true }).fill("2026-11-07");
  await form.getByLabel("Время", { exact: true }).fill("18:00");
  await form.getByLabel("Место или ссылка").fill("Дом Москвы");
  await form.getByLabel("Фото (до 5 МБ)").setInputFiles({
    name: "poster.png", mimeType: "image/png",
    buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl6ZAAAAABJRU5ErkJggg==", "base64"),
  });
  await expect(form.getByRole("img", { name: "Прикреплённая афиша" })).toBeVisible();
  await expect(form.getByText("Сохранено ✓", { exact: true })).toBeVisible();
  await form.getByRole("button", { name: "Сохранить и закрыть" }).click();
  await expect(form).not.toBeVisible();
  await openAdminEventCreate(page);
  await page.getByRole("button", { name: /E2E быстрый анонс/ }).click();
  await expect(form.getByLabel("Текст анонса")).toHaveValue("E2E быстрый анонс\nПолный текст встречи без сокращений.");
  await expect(form.getByRole("img", { name: "Прикреплённая афиша" })).toBeVisible();
  await form.getByRole("button", { name: "Проверить и опубликовать" }).click();
  await expect(form.getByRole("img", { name: "Афиша мероприятия", exact: true })).toBeVisible();
  await form.getByRole("button", { name: "Опубликовать", exact: true }).click();
  await expect(form.getByRole("heading", { name: "Мероприятие опубликовано" })).toBeVisible();
  await form.getByRole("button", { name: "Готово", exact: true }).click();
  // After publish we are on the draft chooser — start a fresh blank form there.
  await page.getByRole("button", { name: "＋ Создать мероприятие", exact: true }).click();
  const fresh = page.getByTestId("event-editor-form");
  await expect(fresh).toBeVisible();
  await expect(fresh.getByLabel("Текст анонса")).toHaveValue("");
  await expect(fresh.getByRole("img")).toHaveCount(0);
});

test("lost publish response retries the same event instead of creating a duplicate", async ({ page }) => {
  await openAdminEventCreate(page);
  let creates = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().endsWith("/api/v1/admin/events/drafts")) creates += 1;
  });
  const form = await ensureEventEditorForm(page);
  // Count only creates after the form is up (auto/chooser may have created one already).
  creates = 0;
  await form.getByLabel("Текст анонса").fill("E2E повтор публикации\nПроверяем восстановление соединения.");
  await form.getByLabel("Место или ссылка").fill("Дом Москвы");
  await form.getByRole("button", { name: "Проверить и опубликовать" }).click();
  const publications: string[] = [];
  await page.route("**/api/v1/admin/events/*/publish?project_topic=true", async (route) => {
    publications.push(route.request().url());
    const response = await route.fetch();
    if (publications.length === 1) await route.abort();
    else await route.fulfill({ response });
  });
  await expect(form.getByRole("button", { name: "Опубликовать", exact: true })).toBeEnabled();
  await form.getByRole("button", { name: "Опубликовать", exact: true }).click();
  await expect(form.getByRole("alert")).toBeVisible();
  await form.getByRole("button", { name: "Опубликовать", exact: true }).click();
  await expect(form.getByRole("heading", { name: "Мероприятие опубликовано" })).toBeVisible();
  expect(creates).toBe(0);
  expect(publications).toHaveLength(2);
  expect(publications[0]).toBe(publications[1]);
});
