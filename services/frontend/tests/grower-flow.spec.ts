import { test, expect } from '@playwright/test';

test("a grower opens North block and sees today's recommendation", async ({ page }) => {
  // 1. Open the home page (baseURL in playwright.config.ts).
  await page.goto('/');

  // 2. Click the link of North block. A link's name is all its text, and a partial name matches.
  await page.getByRole('link', { name: 'North block' }).click();

  // 3. The today panel is on the screen. "Today's recommendation" is its aria-label, not visible text.
  const today = page.getByRole('region', { name: "Today's recommendation" });
  await expect(today).toBeVisible();

  // 4. It says one of the two recommendations. The number depends on the weather, so any number passes.
  await expect(today).toContainText(/Water for \d+ minutes?|No irrigation today/);
});
