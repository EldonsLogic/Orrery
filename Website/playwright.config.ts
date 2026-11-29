import { defineConfig, devices } from '@playwright/test';

/** Browser checks run against the local loopback server; no hosted service is used. */
export default defineConfig({
  testDir: './tests',
  fullyParallel: true,
  reporter: 'list',
  use: { baseURL: 'http://127.0.0.1:5180', trace: 'off', screenshot: 'only-on-failure' },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1536, height: 1024 }, colorScheme: 'light' } },
    { name: 'mobile', use: { ...devices['iPhone 13'], defaultBrowserType: 'chromium', viewport: { width: 390, height: 844 }, colorScheme: 'light' } },
  ],
  webServer: { command: 'npm run dev', url: 'http://127.0.0.1:5180', reuseExistingServer: true },
});
