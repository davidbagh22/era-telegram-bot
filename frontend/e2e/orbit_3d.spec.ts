import { expect, test, type Page } from "@playwright/test";
import { installTelegramStub } from "./helpers_telegram";

async function openHome(page: Page) {
  await installTelegramStub(page);
  await page.addInitScript(() => localStorage.setItem("era.orbit.3d", "force"));
  await page.goto("/app/?devTelegramId=900001#/home");
  await expect(page.locator(".era-orbit-navigator")).toBeVisible();
}

test.describe("3D look", () => {
  test("the orbit turns under a drag, opens on a tap, and survives without WebGL2", async ({ page }) => {
    await openHome(page);
    const webgl = await page.evaluate(() => Boolean(document.createElement("canvas").getContext("webgl2")));
    const orbit = page.locator(".era-orbit-navigator");
    if (webgl) await expect(orbit).toHaveAttribute("data-3d", "true");
    else await expect(orbit).not.toHaveAttribute("data-3d", "true");

    const events = page.locator(".era-orbit-node--events");
    const box = (await events.boundingBox())!;
    if (webgl) {
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      await page.mouse.down();
      await page.mouse.move(box.x + box.width / 2 - 30, box.y + box.height / 2 + 4, { steps: 4 });
      await page.mouse.up();
      await page.waitForTimeout(150);
      expect(page.url()).toContain("#/home");
    }
    // The hit area never moves with the sphere.
    expect(await events.boundingBox()).toEqual(box);
    await events.evaluate((node: HTMLElement) => node.click());
    await expect(page).not.toHaveURL(/#\/home$/);
  });

  test("pause freezes the scene, play resumes it", async ({ page }) => {
    await openHome(page);
    const orbit = page.locator(".era-orbit-navigator");
    const webgl = await page.evaluate(() => Boolean(document.createElement("canvas").getContext("webgl2")));
    if (!webgl) return;
    await expect(orbit).toHaveAttribute("data-3d", "true");
    const pose = () => page.locator(".era-orbit-node__content").first().evaluate((el: HTMLElement) => el.style.transform);
    await page.getByRole("button", { name: /анимац|пауз|Играет/i }).first().click();
    await expect(orbit).toHaveAttribute("data-paused", "true");
    await page.waitForTimeout(1500);
    const still = await pose();
    await page.waitForTimeout(400);
    expect(await pose()).toBe(still);
    await page.getByRole("button", { name: /анимац|пауз|Играет/i }).first().click();
    await expect.poll(pose).not.toBe(still);
  });

  test("reduced motion keeps one fixed pose even under a drag", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await openHome(page);
    const webgl = await page.evaluate(() => Boolean(document.createElement("canvas").getContext("webgl2")));
    if (!webgl) return;
    await expect(page.locator(".era-orbit-navigator")).toHaveAttribute("data-3d", "true");
    const node = page.locator(".era-orbit-node--events");
    const pose = () => node.locator(".era-orbit-node__content").evaluate((el: HTMLElement) => el.style.transform);
    const first = await pose();
    const box = (await node.boundingBox())!;
    await page.mouse.move(box.x + 60, box.y + 60);
    await page.mouse.down();
    await page.mouse.move(box.x - 20, box.y + 70, { steps: 4 });
    await page.waitForTimeout(300);
    expect(await pose()).toBe(first);
    await page.mouse.up();
  });

  test("a pressed card leans towards the finger and returns", async ({ page }) => {
    await installTelegramStub(page);
    await page.goto("/app/?devTelegramId=900001#/events");
    const card = page.locator("button.era-card").first();
    await card.scrollIntoViewIfNeeded();
    const box = (await card.boundingBox())!;
    await page.mouse.move(box.x + 12, box.y + 12);
    await page.mouse.down();
    await expect(card).toHaveAttribute("data-tilt", "");
    await page.mouse.move(2, 2);
    await page.mouse.up();
    await expect(card).not.toHaveAttribute("data-tilt", "");
  });
});
