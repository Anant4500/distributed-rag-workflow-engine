import { defineConfig } from '@playwright/test'

// Tests of the finished website in a real browser: run `npm run build` before `npm test`.
// They answer the requests to the API themselves, so no server has to run.
const address = 'http://127.0.0.1:4173'

export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  reporter: 'list',
  use: {
    baseURL: address,
    // A browser that is installed already: Edge on Windows, Chrome on GitHub.
    channel: process.env.CI ? 'chrome' : 'msedge',
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'computer', use: { viewport: { width: 1440, height: 900 } } },
    { name: 'phone', use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
  ],
  webServer: {
    // `preview` sends the strict security rules that also apply online.
    command: 'node node_modules/vite/bin/vite.js preview --host 127.0.0.1',
    url: address,
  },
})
