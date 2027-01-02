import { expect, test, type Page } from "@playwright/test";

const leader = (id: number, name: string, area: string, extra = {}) => ({
  id, name, area, me: false, posts: [area], rights: ["Даёт задачи своим людям и руководителям"], can_give: true,
  units: [], open: 0, late: 0, review: 0, ...extra,
});
const task = {
  id: 7, title: "Афиша вечера", text: "Два формата", unit: "press", kind: "task", personal: false, position: false, native: true, who: "Тигран Петросян",
  who_id: 3, author: "Давид Багдасарян", for_me: false, from_me: true, due: "2030-01-12T16:00:00Z", late: false, open: true,
  status: "Ждёт проверки", answer: "Готово", points: 0, places: null, team: [], project: null, move: null,
  daily: false, pinged: null, replies: 1, actions: ["approve", "return", "cancel", "comment"],
};
const space = {
  leaders: [leader(1, "Давид Багдасарян", "Председатель", { me: true }), leader(3, "Тигран Петросян", "Пресс-служба", { open: 1, review: 1 }),
    leader(4, "Мария Саргсян", "Внешние связи"), leader(5, "Арам Григорян", "Заместитель, Внешние связи", { can_give: false })],
  vacant: [{ unit: "people", title: "Руководитель по кадровому развитию" }],
  units: [{ key: "press", title: "Пресс-служба", mine: false, lead: "Тигран Петросян", seats: ["press"] },
    { key: "people", title: "Кадровое развитие", mine: false, lead: null, seats: ["people"] }],
  tasks: [task, { ...task, id: 8, title: "Отчёт за декабрь", due: "2026-01-05T16:00:00Z", late: true, status: "Просрочена", answer: null,
    replies: 0, actions: ["move", "remind", "daily", "comment"] }], projects: [], can: { project: true, personal: true },
};

async function open(page: Page, route: string) {
  await page.route("**/api/v1/miniapp/auth", async (r) => {
    const response = await r.fetch();
    const json = await response.json();
    json.user.features = { ...json.user.features, goals_2027: true };
    await r.fulfill({ response, json });
  });
  await page.route("**/api/v1/leader-space", (r) => r.fulfill({ json: space }));
  await page.route("**/api/v1/leader-space/tasks/*", (r) => r.request().method() === "GET" ? r.fulfill({ json: { items: [
    { at: "2030-01-10T08:00:00Z", kind: "comment", text: "Какой формат нужен?", who: "Тигран Петросян", me: false, file: null },
    { at: "2030-01-11T08:00:00Z", kind: "done", text: "Готово, ссылка внутри", who: "Тигран Петросян", me: false, file: { key: "ab", name: "макет.pdf", image: false } }] } }) : r.fallback());
  await page.goto(`/app/?devTelegramId=900003#/${route}`);
}

test("chair gives one task to two leaders from one form", async ({ page }) => {
  let sent: Record<string, unknown> | null = null;
  await page.route("**/api/v1/leader-space/give", (r) => { sent = r.request().postDataJSON(); return r.fulfill({ json: { ids: [8, 9] } }); });
  await open(page, "space/new");
  const sheet = page.getByRole("dialog", { name: "Новое задание" });
  await expect(sheet.getByRole("button", { name: "Выберите, кому" })).toBeDisabled();
  await expect(sheet.getByRole("button", { name: /Арам/ })).toHaveCount(0); // not theirs to give
  await sheet.getByRole("button", { name: /Тигран/ }).click();
  await sheet.getByRole("button", { name: /Мария/ }).click();
  await sheet.getByLabel("Что сделать").fill("Отчёт за январь");
  await sheet.getByRole("button", { name: "Завтра" }).click();
  await sheet.getByRole("button", { name: "Отправить · 2" }).click();
  await expect(page.getByText("Отправлено: Тигран Петросян, Мария Саргсян")).toBeVisible();
  await expect(sheet).toHaveCount(0);
  await page.getByText("Настройки команды").click();
  await page.getByRole("button", { name: /Департаменты/ }).click();
  await page.getByRole("button", { name: /К команде/ }).click();
  await expect(page.getByRole("button", { name: "＋ Дать задание" })).toBeVisible();
  await expect(sheet).toHaveCount(0); // the link works once
  expect(sent).toMatchObject({ people: [3, 4], units: [], title: "Отчёт за январь", kind: "task", personal: false });
  expect(String(sent!["deadline"])).toMatch(/^\d{4}-\d\d-\d\dT20:00$/);
});

test("a bot link opens the exact task, a leader has an own window", async ({ page }) => {
  await open(page, "space/7");
  await expect(page.getByRole("button", { name: "Принять результат" })).toBeVisible();
  await expect(page.getByText("Какой формат нужен?")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText("Ждут вашего решения · 1")).toBeVisible();
  await page.locator(".era-desk").getByRole("button", { name: "Люди", exact: true }).click();
  await page.getByRole("button", { name: /Тигран Петросян.*на проверке/ }).click();
  await expect(page.getByRole("heading", { name: "На проверке · 1" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  await page.getByRole("button", { name: "Дать задание" }).click();
  await expect(page.getByRole("dialog").getByRole("button", { name: /Тигран/ })).toHaveAttribute("aria-pressed", "true");
});

test("feed is sorted by urgency, the answer and the reminder live in the task", async ({ page }) => {
  const sent: Record<string, unknown>[] = [];
  await open(page, "space");
  await page.route("**/api/v1/leader-space/tasks/*", (r) => {
    if (r.request().method() !== "POST") return r.fallback();
    sent.push(r.request().postDataJSON());
    return r.fulfill({ json: { id: 8, status: "new" } });
  });
  await expect(page.getByRole("heading", { name: "Просрочено · 1" })).toBeVisible();
  await page.getByRole("button", { name: /^Просрочено 1/ }).click();
  await expect(page.getByRole("heading", { name: "Ждут вашего решения · 1" })).toBeVisible(); // a decision is never filtered out
  await page.getByRole("button", { name: /Отчёт за декабрь/ }).click();
  const sheet = page.getByRole("dialog", { name: "Отчёт за декабрь" });
  await sheet.getByRole("button", { name: "Напомнить сейчас" }).click();
  await expect(sheet.getByText("Напоминание отправлено.")).toBeVisible();
  await expect(sheet.getByRole("button", { name: "Отправить" })).toBeDisabled();
  await sheet.getByLabel("Вопрос или ответ").fill("Когда будет готово?");
  await sheet.getByRole("button", { name: "Отправить" }).click();
  await expect(sheet.getByLabel("Вопрос или ответ")).toHaveValue("");
  expect(sent).toEqual([{ action: "remind" }, { action: "comment", text: "Когда будет готово?" }]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
});

test("an answer carries a file, a received file goes to the chat", async ({ page }) => {
  const calls: string[] = [];
  await open(page, "space/8");
  await page.route("**/api/v1/leader-space/tasks/8/file**", (r) => {
    calls.push(new URL(r.request().url()).pathname.split("leader-space")[1]!);
    return r.fulfill({ json: { id: 8, status: "new", ok: true } });
  });
  const sheet = page.getByRole("dialog", { name: "Отчёт за декабрь" });
  await sheet.getByRole("button", { name: /макет.pdf/ }).click();
  await expect(sheet.getByText("✓ Уже в чате бота")).toBeVisible();
  await sheet.getByLabel("Приложить фото или файл").setInputFiles({ name: "итог.txt", mimeType: "text/plain", buffer: Buffer.from("x") });
  await expect(sheet.getByText("итог.txt")).toBeVisible();
  await sheet.getByRole("button", { name: "Отправить" }).click();
  await expect(sheet.getByText("итог.txt")).toHaveCount(0);
  expect(calls).toEqual(["/tasks/8/file/ab", "/tasks/8/file"]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
});

test("a leader starts from the panel on the first screen and answers there", async ({ page }) => {
  await open(page, "home");
  const panel = page.locator(".era-home-desk");
  await expect(panel.getByRole("heading", { name: "Панель руководителя" })).toBeVisible();
  await expect(page.getByText("ЭРА в цифрах")).toHaveCount(0);
  await expect(panel.getByRole("button", { name: /Ждут вас: 1, просрочено: 1, в работе: 2/ })).toBeVisible();
  await panel.getByRole("button", { name: /Афиша вечера/ }).click();
  await expect(page.getByRole("dialog", { name: "Афиша вечера" }).getByRole("button", { name: "Принять результат" })).toBeVisible();
  await page.keyboard.press("Escape");
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  await panel.getByRole("button", { name: "Все задания и люди" }).click();
  await expect(page.getByRole("button", { name: "＋ Дать задание" })).toBeVisible();
});

const goal = (id: number, owner: string, title: string, extra = {}) => ({ id, owner, area: owner === "chair" ? "Вся команда" : "Пресс-служба", lead: null,
  title, unit: "участников", start: 0, target: 100, value: 10, count: 0, draft: false, synced: false, mine: false, can_edit: true, score: 90,
  expected: 12, month: 3, forecast: null, state: "ok", ...extra });
const year = (value: number) => ({ year: 2027, can_confirm: true, owners: [{ owner: "press", area: "Пресс-служба" }],
  missing: [{ owner: "people", area: "Кадровое развитие", mine: false }],
  index: { value: 72, week: 4, parts: [{ key: "goals", label: "Цели года", weight: 40, value: 90, fact: "целей в расчёте: 2", about: "По плану года." },
    { key: "timing", label: "Задачи в срок", weight: 25, value: null, fact: null, about: "Доля задач." }] },
  goals: [goal(1, "chair", "Участники общего чата", { start: 266, target: 500, value, synced: true }),
    goal(2, "press", "Охват публикаций", { draft: true, target: 1_000_000, unit: "просмотров" })] });

test("a leader adds to the common counter, the coefficient explains itself", async ({ page }) => {
  let value = 266;
  const sent: Record<string, unknown>[] = [];
  await page.route("**/api/v1/year-goals", (r) => r.fulfill({ json: year(value) }));
  await page.route("**/api/v1/year-goals/1", (r) => r.fulfill({ json: { people: [], entries: value > 266 ? [
    { id: 5, amount: 5, note: "Встреча в школе", day: "2027-01-02", who: "Давид Багдасарян", can_remove: true }] : [],
    points: [{ day: "2027-01-01", value: 266 }, { day: "2027-01-02", value }] } }));
  await page.route("**/api/v1/year-goals/1/entries", (r) => { sent.push(r.request().postDataJSON()); value += 5; return r.fulfill({ json: { added: true } }); });
  await open(page, "space");
  const card = page.getByRole("region", { name: "Общие цели" });
  await expect(card.getByRole("meter")).toHaveAttribute("aria-valuenow", "72");
  await expect(card.getByText("По плану года.", { exact: false })).toBeHidden();
  await card.getByRole("button", { name: /Коэффициент ЭРА/ }).click();
  await expect(card.getByText("По плану года.", { exact: false })).toBeVisible();
  await card.getByRole("button", { name: /Участники общего чата/ }).click();
  const sheet = page.getByRole("dialog", { name: "Участники общего чата" });
  await expect(sheet.getByRole("button", { name: "Укажите число" })).toBeDisabled();
  await sheet.getByRole("button", { name: "+1", exact: true }).click();
  await sheet.getByLabel("Сколько добавилось").fill("5");
  await sheet.getByLabel("Что сделали").fill("Встреча в школе");
  await sheet.getByRole("button", { name: "Добавить +5" }).click();
  await expect(sheet.getByText("Добавлено +5. Спасибо!")).toBeVisible();
  await expect(sheet.getByText("271", { exact: false }).first()).toBeVisible();
  await expect(sheet.getByRole("img", { name: /сейчас 271/ })).toBeVisible();
  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatchObject({ amount: 5, note: "Встреча в школе" });
  expect(String(sent[0]["token"]).length).toBeGreaterThan(7);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
});

test("the chair confirms a proposed goal and sets a missing one", async ({ page }) => {
  const sent: [string, Record<string, unknown>][] = [];
  await page.route("**/api/v1/year-goals/2", (r) => {
    if (r.request().method() === "GET") return r.fulfill({ json: { people: [], entries: [], points: [] } });
    sent.push([r.request().method(), r.request().postDataJSON()]);
    return r.fulfill({ json: { id: 2 } });
  });
  await page.route("**/api/v1/year-goals", (r) => {
    if (r.request().method() === "GET") return r.fulfill({ json: year(266) });
    sent.push(["POST", r.request().postDataJSON()]);
    return r.fulfill({ json: { id: 3 } });
  });
  await open(page, "space");
  await page.getByText("Цели департаментов").click();
  await page.getByRole("button", { name: /Охват публикаций/ }).click();
  await page.getByRole("button", { name: "Утвердить цель" }).click();
  await expect(page.getByText("Цель утверждена.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", { name: /Новая цель/ }).click();
  const sheet = page.getByRole("dialog", { name: "Цель на год" });
  await sheet.getByLabel("Чья цель").selectOption("press");
  await sheet.getByRole("textbox", { name: "Цель", exact: true }).fill("Интервью");
  await sheet.getByLabel("К концу года").fill("12");
  await sheet.getByRole("button", { name: "Сохранить цель" }).click();
  await expect(sheet).toHaveCount(0);
  expect(sent).toEqual([["PUT", { title: "Охват публикаций", unit: "просмотров", start: 0, target: 1_000_000 }],
    ["POST", { owner: "press", title: "Интервью", unit: "", start: 0, target: 12 }]]);
});

test("common goals stay with the tasks and a refused message is visible", async ({ page }) => {
  await page.route("**/api/v1/year-goals", (r) => r.fulfill({ json: year(266) }));
  await open(page, "space");
  await page.route("**/api/v1/leader-space", (r) => r.fulfill({ json: { ...space,
    leaders: space.leaders.map(l => l.id === 3 ? { ...l, unreached: true } : l), tasks: [{ ...task, unreached: true }] } }));
  await page.reload();
  const goals = page.getByRole("region", { name: "Общие цели" });
  await expect(goals.getByText("Участники общего чата")).toBeVisible();
  await page.getByRole("button", { name: /Афиша вечера/ }).click();
  await expect(page.getByText(/Последнее сообщение до Тигран Петросян не дошло/)).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Люди", exact: true }).or(page.getByRole("tab", { name: "Люди" })).first().click();
  await expect(page.getByText("Сообщения не доходят")).toBeVisible();
  await expect(goals).toBeHidden();
});
