import { fileURLToPath } from "node:url";
import { defineConfig, devices } from "@playwright/test";

// The e2e run gets its own database, API and web server on separate ports, so it never
// touches development data. The database is reset (migrated down and up) on every run.
const API_PORT = Number(process.env.E2E_API_PORT ?? 8010);
const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 3010);
const DB = process.env.E2E_DATABASE_URL ?? "postgresql+asyncpg://localhost:5432/command_center_e2e";
const WEB = `http://localhost:${WEB_PORT}`;

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: WEB,
    timezoneId: "Asia/Kolkata",
    locale: "en-GB",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `cd ../backend && .venv/bin/alembic downgrade base && .venv/bin/alembic upgrade head && .venv/bin/uvicorn app.main:app --port ${API_PORT}`,
      url: `http://127.0.0.1:${API_PORT}/api/v1/healthz`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        DATABASE_URL: DB,
        ALLOW_SIGNUP: "true",
        ALLOWED_ORIGINS: JSON.stringify([WEB, `http://127.0.0.1:${WEB_PORT}`]),
        // No model download and no API key in e2e: a lexical embedder and a scripted
        // assistant (backend/app/modules/assistant/model.py, ScriptedAssistant).
        EMBEDDER: "hash",
        ANTHROPIC_API_KEY: "",
        ASSISTANT_SCRIPT: fileURLToPath(new URL("e2e/fixtures/assistant-script.json", import.meta.url)),
        DATA_DIR: fileURLToPath(new URL("test-results/e2e-data", import.meta.url)),
      },
    },
    {
      command: process.env.E2E_WEB_COMMAND ?? `npx next dev --port ${WEB_PORT}`,
      url: `${WEB}/login`,
      reuseExistingServer: false,
      timeout: 180_000,
      env: { API_INTERNAL_URL: `http://127.0.0.1:${API_PORT}`, PORT: String(WEB_PORT) },
    },
  ],
});
