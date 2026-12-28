import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

async function checkPage(page: Page) {
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
    page.viewportSize()!.width,
  );
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.map(({ id, nodes }) => ({ id, targets: nodes.map((n) => n.target) }))).toEqual([]);
}

for (const width of [320, 1280]) {
  test.describe(`At ${width}px`, () => {
    test.use({ viewport: { width, height: 850 } });

    test("public pages render without hydration errors or overflow", async ({ page }) => {
      const errors: string[] = [];
      page.on("pageerror", (error) => errors.push(error.message));
      for (const path of ["/", "/login", "/signup", "/privacy"]) {
        await page.goto(path);
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        await checkPage(page);
      }
      expect(errors).toEqual([]);
    });

    test("recorder fits, and search returns focus on Escape", async ({ page }) => {
      await page.addInitScript(() => localStorage.setItem("voxai_token", "fixture"));
      await page.route("**/api/auth/me", (route) => route.fulfill({
        json: { id: "person", full_name: "Test User", email: "test@example.com" },
      }));
      await page.route("**/api/health", (route) => route.fulfill({
        json: { ai: { diarization_active: false, diarization_provider: "none" } },
      }));
      await page.goto("/live");
      const start = page.getByRole("button", { name: "Start recording" });
      await expect(start).toBeVisible();
      await expect(page.getByText(/single speaker/i)).toBeVisible();
      await expect(start).toBeInViewport({ ratio: 1 });
      if (width < 1024) {
        const button = await start.boundingBox();
        const nav = await page.getByRole("navigation", { name: "Main navigation" }).boundingBox();
        expect(button!.y + button!.height).toBeLessThan(nav!.y);
      }
      await checkPage(page);
      const trigger = page.getByRole("button", { name: /Quick search|Search all meetings/ });
      await trigger.click();
      const field = page.getByRole("textbox", { name: "Search meetings" });
      await expect(field).toBeFocused();
      await page.keyboard.press("Shift+Tab");
      await expect(page.getByRole("button", { name: "Close dialog" })).toBeFocused();
      await page.keyboard.press("Escape");
      await expect(trigger).toBeFocused();
    });
  });
}
