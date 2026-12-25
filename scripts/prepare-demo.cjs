// Python Web Services may have installed only requirements.txt at build time.
const { existsSync } = require("node:fs");
const { execSync } = require("node:child_process");

if (!existsSync("web/dist/render-demo.txt") || !existsSync("web/dist/index.html")) {
  execSync("npm run build", { stdio: "inherit" });
}
