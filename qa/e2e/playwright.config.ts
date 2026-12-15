import { defineConfig, devices } from "@playwright/test";
import { env } from "./lib/env";

// One worker, in order: the journeys share one school (qa2), logins are limited
// to 5 a minute per IP, and every full page load spends one token refresh.
export default defineConfig({
  testDir: "./tests",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { open: "never" }], ["json", { outputFile: "test-results/results.json" }]],
  use: {
    ...devices["Desktop Chrome"],
    baseURL: env.QA2_URL,
    viewport: { width: 1366, height: 900 },
    userAgent: `${devices["Desktop Chrome"].userAgent} kowe-qa-claude/1.0`,
    actionTimeout: 15_000,
  },
});
