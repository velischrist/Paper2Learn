import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig } from "@playwright/test";

// Runs in mock mode on its own ports and data folder, so it needs no API key and
// doesn't touch a running app. PW_CHANNEL=chrome uses an installed Chrome.
const BACKEND_PORT = "8011";
const FRONTEND_PORT = "5184";

export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  use: {
    baseURL: `http://127.0.0.1:${FRONTEND_PORT}`,
    channel: process.env.PW_CHANNEL,
    viewport: { width: 1280, height: 850 },
  },
  webServer: [
    {
      command: `uv run uvicorn app.main:app --port ${BACKEND_PORT} --log-level warning`,
      cwd: "../backend",
      url: `http://127.0.0.1:${BACKEND_PORT}/docs`,
      env: {
        PAPER2LEARN_MOCK_LLM: "true",
        OPENROUTER_API_KEY: "test-key",
        PAPER2LEARN_DATA_DIR: mkdtempSync(join(tmpdir(), "paper2learn-e2e-")),
      },
    },
    {
      command: `npx vite --host 127.0.0.1 --port ${FRONTEND_PORT} --strictPort`,
      url: `http://127.0.0.1:${FRONTEND_PORT}`,
      env: { BACKEND_PORT },
    },
  ],
});
