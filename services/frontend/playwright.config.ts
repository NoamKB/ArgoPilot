import { defineConfig, devices } from '@playwright/test';

/**
 * UI tests: a real browser uses the running app the way a grower does.
 * The app and its three services must already be running; Playwright does not start them.
 * See https://playwright.dev/docs/test-configuration.
 */
export default defineConfig({
  testDir: './tests',
  /* Fail the build on CI if you accidentally left test.only in the source code. */
  forbidOnly: !!process.env.CI,
  /* An HTML report in playwright-report/; CI uploads it as an artifact. Never open it automatically. */
  reporter: [['html', { open: 'never' }], ['list']],
  use: {
    /* page.goto('/') opens this address. BASE_URL points the tests at another running frontend. */
    baseURL: process.env.BASE_URL ?? 'http://localhost:3000',
    /* A trace of every step when a test fails: open it with npx playwright show-trace. */
    trace: 'retain-on-failure',
  },
  /* Chromium only: the one browser the CI job installs. */
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
});
