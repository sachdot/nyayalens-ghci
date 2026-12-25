// Fallback for Python services whose build command only installed requirements.txt.
// Keep type checking in the regular build, outside the small runtime instance.
const { existsSync, writeFileSync } = require("node:fs");
const { execFileSync } = require("node:child_process");
const options = {
  cwd: "web",
  stdio: "inherit",
  env: { ...process.env, RAYON_NUM_THREADS: "1", UV_THREADPOOL_SIZE: "2" },
};
if (!existsSync("web/dist/render-demo.txt") || !existsSync("web/dist/index.html")) {
  execFileSync(process.execPath, [
    process.env.npm_execpath, "ci", "--include=dev", "--no-audit", "--no-fund",
  ], options);
  execFileSync(process.execPath, [
    "node_modules/vite/bin/vite.js", "build", "--mode", "render",
  ], options);
  writeFileSync("web/dist/render-demo.txt", "replay");
}
