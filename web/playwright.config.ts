import { defineConfig, devices } from "@playwright/test";

// Local E2E: needs Postgres, Catalog, Profile and Recommender running (see the README). The web app
// is started here with `npm run dev` unless one is already listening on port 3000.
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000, // an agent call takes a few seconds
  expect: { timeout: 30_000 },
  workers: 1, // the tests share one demo profile
  reporter: "list",
  use: { baseURL: "http://localhost:3000", trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "npm run dev",
    url: "http://localhost:3000/healthz",
    reuseExistingServer: true,
    timeout: 120_000,
  },
});
