import { expect, test } from "@playwright/test";

for (const role of [
  { id: 900001, button: null, route: null },
  { id: 900002, button: "Панель лидера", route: "leader" },
  { id: 900003, button: "Панель управления", route: "admin" },
] as const) {
  test(`Home shortcuts are one tap away and role-aware (${role.id})`, async ({ page }) => {
    await page.goto(`/app/?devTelegramId=${role.id}`);
    const actions = page.getByRole("region", { name: "Быстрые действия" });
    await expect(actions.getByRole("button", { name: /Открыть задачи/ })).toBeInViewport();
    await actions.getByRole("button", { name: /Открыть задачи/ }).click();
    await expect(page.getByRole("heading", { name: "Задания", exact: true })).toBeVisible();
    await expect(page).toHaveURL(/#\/tasks$/);
    await page.goBack();
    await actions.getByRole("button", { name: /Найти событие/ }).click();
    await expect(page.getByRole("heading", { name: "Афиша", exact: true })).toBeVisible();
    await expect(page).toHaveURL(/#\/events$/);
    await page.goBack();
    if (role.button) {
      await actions.getByRole("button", { name: new RegExp(role.button) }).click();
      await expect(page).toHaveURL(new RegExp(`#/${role.route}$`));
      if (role.route === "admin") {
        await expect(page.getByRole("navigation", { name: "Разделы управления ЭРА" })).toBeVisible();
      } else {
        await expect(page.getByRole("heading", { name: "Панель", exact: true })).toBeVisible();
      }
    } else {
      await expect(actions.getByRole("button", { name: /Панель/ })).toHaveCount(0);
    }
  });
}

test("home failure does not block access to tasks", async ({ page }) => {
  await page.route("**/api/v1/home", (route) => route.fulfill({ status: 503, json: { detail: "test" } }));
  await page.goto("/app/?devTelegramId=900001");
  await expect(page.getByText("Не получилось загрузить главную", { exact: true })).toBeVisible();
  await page.getByRole("region", { name: "Быстрые действия" }).getByRole("button", { name: /Открыть задачи/ }).click();
  await expect(page.getByRole("heading", { name: "Задания", exact: true })).toBeVisible();
});
