import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.clock.setFixedTime(new Date("2026-11-28T08:00:00Z"));
});

async function openPastEventCard(page: import("@playwright/test").Page) {
  await page.route("**/api/v1/admin/events/operational", (route) =>
    route.fulfill({
      json: [
        {
          id: 901,
          title: "Осенний форум",
          status: "completed",
          event_date: "2026-11-20",
          event_time: "10:00:00",
          location: "Ереван",
          registered: 2,
          free: 18,
          points_for_visit: 50,
          show_in_public_listing: true,
        },
      ],
    }),
  );
  await page.route("**/api/v1/admin/events/901/participants", (route) =>
    route.fulfill({
      json: [
        {
          registration_id: 1,
          participant_id: 11,
          participant_name: "Анна Был",
          first_name: "Анна",
          last_name: "Был",
          organization: "ЭРА",
          phone: null,
          status: "attended",
          registered_at: "2026-11-18T10:00:00Z",
        },
        {
          registration_id: 2,
          participant_id: 12,
          participant_name: "Борис Записан",
          first_name: "Борис",
          last_name: "Записан",
          organization: null,
          phone: null,
          status: "registered",
          registered_at: "2026-11-19T10:00:00Z",
        },
      ],
    }),
  );
  await page.route("**/api/v1/admin/events/901/post-event-certificates", (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    return route.fulfill({
      json: {
        event_id: 901,
        event_title: "Осенний форум",
        event_date: "2026-11-20",
        ready: true,
        reason: null,
        state: "open",
        rev: 1,
        selected_count: 1,
        helper: "Отметьте, кому выдать сертификат за это мероприятие.",
        candidates: [
          {
            user_id: 11,
            name: "Анна Был",
            status: "attended",
            eligible: true,
            selectable: true,
            attended: true,
            no_show: false,
            certificate_id: null,
            certificate_status: null,
            selected: true,
          },
          {
            user_id: 12,
            name: "Борис Записан",
            status: "registered",
            eligible: true,
            selectable: true,
            attended: false,
            no_show: false,
            certificate_id: null,
            certificate_status: null,
            selected: false,
          },
        ],
      },
    });
  });
  await page.route("**/api/v1/admin/events/901/post-event-certificates/selection", async (route) => {
    const body = route.request().postDataJSON() as { mode: string; user_id?: number };
    const selected = body.mode === "all" || body.mode === "attended" || (body.mode === "toggle" && body.user_id === 12);
    await route.fulfill({
      json: {
        event_id: 901,
        event_title: "Осенний форум",
        event_date: "2026-11-20",
        ready: true,
        reason: null,
        state: "open",
        rev: 2,
        selected_count: selected ? 2 : 0,
        helper: "Отметьте, кому выдать сертификат за это мероприятие.",
        candidates: [
          {
            user_id: 11,
            name: "Анна Был",
            status: "attended",
            eligible: true,
            selectable: true,
            attended: true,
            no_show: false,
            certificate_id: null,
            certificate_status: null,
            selected: selected || body.mode === "toggle",
          },
          {
            user_id: 12,
            name: "Борис Записан",
            status: "registered",
            eligible: true,
            selectable: true,
            attended: false,
            no_show: false,
            certificate_id: null,
            certificate_status: null,
            selected: selected,
          },
        ],
      },
    });
  });
  await page.route("**/api/v1/admin/events/901/post-event-certificates/confirm", (route) =>
    route.fulfill({ json: { issued: ["Анна Был"], already: [], skipped: [] } }),
  );
  await page.route("**/api/v1/admin/events/901/post-event-certificates/delivery", (route) =>
    route.fulfill({ json: { sent: 0, pending: 1, skipped: 0, not_queued: 0, attention: [] } }),
  );
  await page.route("**/api/v1/admin/events/attendance-proofs/pending", (route) =>
    route.fulfill({
      json: [
        {
          id: 50,
          event_id: 901,
          event_title: "Осенний форум",
          user_id: 11,
          user_name: "Анна Был",
          status: "pending",
          created_at: "2026-11-20T12:00:00Z",
          photo_url: "/api/v1/admin/events/attendance-proofs/50/photo",
        },
        {
          id: 51,
          event_id: 777,
          event_title: "Другое",
          user_id: 99,
          user_name: "Чужой",
          status: "pending",
          created_at: "2026-11-20T12:00:00Z",
          photo_url: "/api/v1/admin/events/attendance-proofs/51/photo",
        },
      ],
    }),
  );
  await page.route("**/api/v1/admin/events/attendance-proofs/*/photo", (route) =>
    route.fulfill({ status: 200, contentType: "image/jpeg", body: Buffer.from([0xff, 0xd8, 0xff, 0xd9]) }),
  );
  await page.route("**/api/v1/admin/events/901/activities", (route) => route.fulfill({ json: [] }));

  await page.goto("/app/?devTelegramId=900003");
  await page.getByRole("navigation", { name: "Основная навигация" }).getByRole("button", { name: "Я", exact: true }).click();
  await page.getByRole("button", { name: /Управление ЭРА/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Аналитика" })).toBeVisible();
  await page.getByRole("navigation", { name: "Разделы управления ЭРА" }).getByRole("button", { name: "События", exact: true }).click();
  await page.getByText("Осенний форум").click();
  await expect(page.getByRole("heading", { name: "Осенний форум" })).toBeVisible();
}

test("event card certificates open issuance path with helpers, not portfolio", async ({ page }) => {
  await openPastEventCard(page);
  await expect(page.getByTestId("event-post-certificates")).toBeVisible();
  await expect(page.getByTestId("participant-row-2").getByText("Записался", { exact: true })).toBeVisible();
  const statusHelp = page.locator("details").filter({ hasText: "Что значат статусы" });
  await statusHelp.locator("summary").click();
  // Glossary <li> only — row helper <p> reuses the same sentence and must not match.
  await expect(
    statusHelp.getByRole("listitem").filter({ hasText: "Записался — Записался на мероприятие, приход ещё не подтверждал." }),
  ).toBeVisible();
  await page.getByTestId("event-post-certificates").click();
  await expect(page.getByTestId("event-certs-panel")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Выдать сертификаты участникам" })).toBeVisible();
  await expect(page.getByText(/не раздел «Письма и портфолио»/)).toBeVisible();
  await expect(page.getByText("Анна Был")).toBeVisible();
  await page.getByTestId("event-certs-go-confirm").click();
  await expect(page.getByTestId("event-certs-confirm")).toBeVisible();
  await page.getByRole("button", { name: /Подтвердить выдачу/ }).click();
  await expect(page.getByTestId("event-certs-done")).toBeVisible();
  await expect(page.getByText("Выдано сейчас: 1")).toBeVisible();
});

test("post-event photo button keeps this eventId context", async ({ page }) => {
  await openPastEventCard(page);
  await page.getByTestId("event-post-photos").click();
  await expect(page.getByText(/Показаны селфи только выбранного мероприятия/)).toBeVisible();
  await expect(page.getByText("Анна Был")).toBeVisible();
  await expect(page.getByText("Чужой")).toHaveCount(0);
});

test("all-tools photo queue clears stale event filter", async ({ page }) => {
  await openPastEventCard(page);
  await page.getByTestId("event-post-photos").click();
  await expect(page.getByText(/Показаны селфи только выбранного мероприятия/)).toBeVisible();

  await page.getByRole("navigation", { name: "Разделы управления ЭРА" }).getByRole("button", { name: "Аналитика", exact: true }).click();
  await page.getByRole("button", { name: /Все инструменты/ }).click();
  await page.getByRole("button", { name: /Фото-подтверждения участия/ }).click();
  await expect(page.getByText(/Общая очередь/)).toBeVisible();
  await expect(page.getByText("Анна Был")).toBeVisible();
  await expect(page.getByText("Чужой")).toBeVisible();
});

test("post-event activities button opens this event manage path", async ({ page }) => {
  await openPastEventCard(page);
  await page.getByTestId("event-post-activities").click();
  await expect(page.getByText("Новые активности")).toBeVisible();
  await expect(page.getByText(/именно для выбранного мероприятия/)).toBeVisible();
  await expect(page.getByRole("button", { name: "← К мероприятию" })).toBeVisible();
});

test("all tools renames portfolio path clearly", async ({ page }) => {
  await page.goto("/app/?devTelegramId=900003");
  await page.getByRole("navigation", { name: "Основная навигация" }).getByRole("button", { name: "Я", exact: true }).click();
  await page.getByRole("button", { name: /Управление ЭРА/ }).click();
  await page.getByRole("button", { name: /Все инструменты/ }).click();
  await expect(page.getByRole("button", { name: /Письма и портфолио/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /Сертификаты и портфолио/ })).toHaveCount(0);
});
