import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests",
  testMatch: /.*\.spec\.ts/,
  workers: 1,
  timeout: 120000,
  webServer: [
    {
      command: "..\\.venv\\Scripts\\python.exe -B tests/server.py",
      url: "http://127.0.0.1:8000/openapi.json",
      reuseExistingServer: process.env.NYAYA_REUSE === "1",
      timeout: 60000,
    },
    {
      command:
        process.env.NYAYA_PREVIEW === "1"
          ? "npm.cmd exec --offline -- vite preview --host 127.0.0.1 --port 5173 --strictPort"
          : "npm.cmd run dev",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: process.env.NYAYA_REUSE === "1",
      timeout: 60000,
    },
  ],
  use: {
    baseURL: "http://127.0.0.1:5173",
    channel: "msedge",
    viewport: { width: 1366, height: 768 },
    reducedMotion: "reduce",
  },
});
