import { defineConfig, devices } from "@playwright/test";

// Browser tests run against the real API serving the built UI (`npm run build` first) and a
// throwaway database prepared by `idea_factory.cli setup` + factory/tests/e2e_seed.py.
// DATABASE_URL must point at that database. Nothing here calls an AI provider.
const PORT = Number(process.env.E2E_PORT ?? 8799);

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "off",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1400, height: 950 } } }],
  webServer: {
    command: `uv run --directory ../factory python -m idea_factory.api --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/`,
    timeout: 120_000,
    reuseExistingServer: false,
    stdout: "pipe",
    stderr: "pipe",
  },
});
