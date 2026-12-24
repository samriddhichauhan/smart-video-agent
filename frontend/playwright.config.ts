import { defineConfig, devices } from "@playwright/test";

const API = "http://127.0.0.1:8100";
const WEB = "http://localhost:3100";
// PLAYWRIGHT_CHANNEL=msedge (or chrome) uses an installed browser instead of Playwright's own.
const channel = process.env.PLAYWRIGHT_CHANNEL;

export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  workers: 4,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  reporter: "list",
  use: { baseURL: WEB, channel, trace: "retain-on-failure" },
  projects: [
    // The first requests after a build can be very slow while Windows reads the new files.
    { name: "warm-up", testMatch: "warm-up.ts", use: { ...devices["Desktop Chrome"], channel } },
    { name: "desktop", use: { ...devices["Desktop Chrome"], channel }, dependencies: ["warm-up"] },
    { name: "mobile", use: { ...devices["Pixel 7"], channel }, grep: /@mobile/, dependencies: ["warm-up"] },
  ],
  webServer: [
    { command: `${process.env.PYTHON ?? "python"} e2e/backend.py`, url: `${API}/health`, timeout: 60_000 },
    {
      command: "npm run start -- -p 3100", // needs a fresh `npm run build`
      url: WEB,
      timeout: 60_000,
      env: { BACKEND_URL: API, COOKIE_SECURE: "false" },
    },
  ],
});
