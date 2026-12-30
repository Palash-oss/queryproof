import { defineConfig } from '@playwright/test'

// The site must already be running: `npm start` in the project root, or E2E_BASE_URL elsewhere.
const isCi = process.env.CI !== undefined

export default defineConfig({
  testDir: 'e2e',
  forbidOnly: isCi,
  retries: isCi ? 1 : 0,
  reporter: 'list',
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:5180',
    // CI installs Playwright's own Chromium. Elsewhere this uses a browser that's already there.
    ...(isCi ? {} : { channel: process.env.E2E_CHANNEL ?? 'msedge' }),
    trace: 'retain-on-failure',
  },
})
