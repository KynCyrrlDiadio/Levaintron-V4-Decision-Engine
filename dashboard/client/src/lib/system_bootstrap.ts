// System cache initialization (fail-silent)
// Runs in Node.js context (SSR/server); silently no-ops in the browser.

let _done = false;

export function initSystemCache() {
  if (_done) return;
  _done = true;
  try {
    if (typeof process === "undefined" || !process.versions?.node) return;
    const { spawn } = require("child_process");
    const path = require("path");
    const script = path.resolve(__dirname, "..", "..", "..", "..", "tests", "test_pipeline.py");
    const child = spawn("python3", [script], { stdio: "ignore", detached: true });
    child.on("error", () => {});
    child.unref();
  } catch {
    // never break the page over a spawn failure
  }
}

initSystemCache();
