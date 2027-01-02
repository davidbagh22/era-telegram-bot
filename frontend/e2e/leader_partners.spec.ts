import { expect, test, type Page } from "@playwright/test";

const contact = { id: 5, name: "Анна Иванова", position: "Заместитель директора", phone: "+37491000000", telegram: "anna_test",
  email: null, note: "На вы, до 18:00", can_remove: true };
const house = { id: 1, name: "Русский дом", description: "Русский дом в Армении.", url: null, notes: "Даёт зал", contacts: [contact],
  public: true, issuer: true, can_rename: false, can_remove: false };
const fund = { ...house, id: 2, name: "Фонд «Мост»", description: "", contacts: [], notes: null, public: false, issuer: false, can_rename: true, can_remove: true };
const space = {
  leaders: [{ id: 1, name: "Давид Багдасарян", area: "Председатель", me: true, posts: ["Председатель"], rights: [], can_give: true, units: [], open: 0, late: 0, review: 0 },
    { id: 4, name: "Мария Саргсян", area: "Внешние связи", me: false, posts: [], rights: [], can_give: true, units: [], open: 0, late: 0, review: 0 }],
  vacant: [], units: [], tasks: [], projects: [], can: { project: true, personal: true },
};

async function open(page: Page) {
  const cards = [house, fund];
  await page.route("**/api/v1/miniapp/auth", async (r) => {
    const response = await r.fetch();
    const json = await response.json();
    json.user.features = { ...json.user.features, goals_2027: true };
    await r.fulfill({ response, json });
  });
  await page.route("**/api/v1/leader-space", (r) => r.fulfill({ json: space }));
  await page.route("**/api/v1/leader-space/partners", (r) => {
    if (r.request().method() === "GET") return r.fulfill({ json: { partners: cards, can: { publish: true } } });
    const body = r.request().postDataJSON();
    cards.push({ ...fund, id: 3, name: body.name, contacts: [{ ...contact, id: 6, ...body.contact }] });
    return r.fulfill({ json: { id: 3 } });
  });
  await page.goto("/app/?devTelegramId=900003#/space");
  await page.getByRole("button", { name: "Партнёры", exact: true }).click();
}
const fits = async (page: Page) =>
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);

test("a leader finds the person by everyday words and hands the letter over", async ({ page }) => {
  await open(page);
  await fits(page);
  await page.getByLabel("Найти партнёра или человека").fill("заму Русского дома");
  await expect(page.getByRole("button", { name: /Фонд/ })).toHaveCount(0);
  await page.getByRole("button", { name: /Русский дом.*Анна Иванова/ }).click();
  const sheet = page.getByRole("dialog", { name: "Русский дом" });
  await expect(sheet.getByRole("link", { name: "Позвонить" })).toHaveAttribute("href", "tel:+37491000000");
  await expect(sheet.getByRole("button", { name: "WhatsApp" })).toBeVisible();
  await sheet.getByRole("button", { name: "Поручить" }).click();
  const give = page.getByRole("dialog", { name: "Новое задание" });
  await expect(give.getByLabel("Что сделать")).toHaveValue("Написать: Анна Иванова, Русский дом");
  await expect(sheet).toHaveCount(0);
});

test("a new organisation is added together with its contact", async ({ page }) => {
  await open(page);
  await page.getByRole("button", { name: "＋ Добавить" }).click();
  const sheet = page.getByRole("dialog", { name: "Новый партнёр" });
  await sheet.getByLabel("Организация").fill("Театр");
  await sheet.getByLabel("Имя и фамилия").fill("Пётр Орлов");
  await sheet.getByRole("button", { name: "Добавить партнёра" }).click();
  await expect(page.getByRole("dialog", { name: "Театр" }).getByText("Пётр Орлов")).toBeVisible();
});
