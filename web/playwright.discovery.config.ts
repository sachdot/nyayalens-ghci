import { defineConfig } from "@playwright/test";

// Separate ports keep this away from a running workspace and its evidence.
export default defineConfig({
  testDir: "tests",
  testMatch: /(discovery|minimizer)\.browser\.ts/,
  workers: 1,
  timeout: 120000,
  webServer: [
    {
      command: "..\\.venv\\Scripts\\python.exe -B tests/discovery_server.py",
      url: "http://127.0.0.1:8010/openapi.json",
      timeout: 60000,
    },
    {
      command:
        "node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 3000 --strictPort",
      url: "http://127.0.0.1:3000",
      env: { VITE_API_BASE_URL: "http://127.0.0.1:8010" },
      timeout: 60000,
    },
  ],
  use: {
    baseURL: "http://127.0.0.1:3000",
    channel: "msedge",
    viewport: { width: 1366, height: 768 },
    reducedMotion: "reduce",
  },
});
