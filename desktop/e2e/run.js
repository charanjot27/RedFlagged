"use strict";
// End-to-end: the real app (Electron) against the real Red Flagged server.
// Linux: run under a virtual screen, e.g. `xvfb-run -a npm run e2e`.
// Needs the Python backend installed (`pip install -e .` in the repository root).

const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { _electron: electron } = require("playwright");

const ROOT = path.join(__dirname, "..");
const PORT = Number(process.env.RF_E2E_PORT || 8792);
const SERVER = `http://127.0.0.1:${PORT}`;
const SCAM = "URGENT: your SBI account will be blocked today. Share the OTP you received now to keep it open.";

function startBackend(dataDir) {
  const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
  const proc = spawn(python, ["-m", "redflagged.entrypoints.cli", "serve", "--port", String(PORT)], {
    env: { ...process.env, LOCAL_STORE: "memory", LOCAL_DATA_DIR: dataDir },
    stdio: ["ignore", "pipe", "pipe"],
  });
  proc.stderr.on("data", (d) => process.env.RF_E2E_VERBOSE && process.stderr.write(d));
  return proc;
}

async function waitForServer() {
  for (let i = 0; i < 60; i++) {
    try {
      if ((await fetch(`${SERVER}/index.html`)).ok) return;
    } catch {
      /* not up yet */
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error("backend did not start");
}

async function launch(userData) {
  // RF_E2E_EXECUTABLE: test a packaged build (e.g. dist/linux-unpacked/redflagged-desktop) instead of the source.
  const executablePath = process.env.RF_E2E_EXECUTABLE || undefined;
  const args = executablePath ? [] : [ROOT];
  if (process.platform === "linux") args.unshift("--no-sandbox"); // containers run as root
  const app = await electron.launch({ executablePath, args, env: { ...process.env, RF_E2E: "1", RF_USER_DATA: userData } });
  if (process.env.RF_E2E_VERBOSE) {
    app.process().stderr.on("data", (d) => process.stderr.write(d));
    app.process().stdout.on("data", (d) => process.stderr.write(d));
  }
  return app;
}

function userDataWith(settings) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rf-desktop-"));
  if (settings) fs.writeFileSync(path.join(dir, "settings.json"), JSON.stringify(settings));
  return dir;
}

async function popupText(app) {
  for (let i = 0; i < 40; i++) {
    const page = app.windows().find((w) => w.url().endsWith("popup.html"));
    if (page) {
      const text = await page.textContent("#headline");
      const state = await page.evaluate(() => document.body.dataset.state);
      if (state === "done") return { text, verdict: await page.evaluate(() => document.body.dataset.verdict), page };
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error("popup did not show an answer");
}

async function main() {
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "rf-backend-"));
  const backend = startBackend(dataDir);
  let app;
  try {
    await waitForServer();

    // 1. Before consent nothing is sent: the settings window opens instead.
    app = await launch(userDataWith({ consented: false, server: SERVER }));
    const blocked = await app.evaluate(async ({ clipboard }) => {
      await clipboard.writeText("Share your OTP now");
      return globalThis.__redflagged.checker.checkClipboard();
    });
    assert.equal(blocked, null);
    await app.firstWindow();
    assert.ok(app.windows().some((w) => w.url().endsWith("settings.html")), "settings window opens for consent");
    await app.close();
    console.log("ok 1 - no check before consent");

    // 2. A copied scam message gets the server's answer in the popup.
    app = await launch(userDataWith({ consented: true, server: SERVER, language: "en" }));
    const view = await app.evaluate(async ({ clipboard }, scam) => {
      await clipboard.writeText(scam);
      return globalThis.__redflagged.checker.checkClipboard();
    }, SCAM);
    assert.match(view.headline, /^(⚠️|🚩)/u);
    assert.match(view.body, /OTP/);
    const shown = await popupText(app);
    assert.equal(shown.text, view.headline);
    assert.equal(shown.text.toLowerCase().includes("safe"), false);
    console.log("ok 2 - copied scam message:", shown.text);

    // 3. A copied ordinary message.
    const normal = await app.evaluate(async ({ clipboard }) => {
      await clipboard.writeText("Meeting moved to 4 pm tomorrow, see you at the office.");
      return globalThis.__redflagged.checker.checkClipboard();
    });
    assert.equal(normal.verdict, "NOTHING_BAD_FOUND");
    console.log("ok 3 - ordinary message:", normal.headline);

    // 3b. The shortcut checks highlighted text first (Linux: the selection clipboard), the copy otherwise.
    const highlighted = await app.evaluate(async ({ clipboard }, scam) => {
      await clipboard.writeText("Meeting moved to 4 pm tomorrow, see you at the office.");
      await clipboard.selection.writeText(scam);
      return globalThis.__redflagged.checker.checkSelectionOrClipboard();
    }, SCAM);
    assert.ok(["DANGER", "NOT_SURE"].includes(highlighted.verdict), "highlighted scam text was checked");
    const fallback = await app.evaluate(async ({ clipboard }) => {
      await clipboard.selection.clear();
      return globalThis.__redflagged.checker.checkSelectionOrClipboard();
    });
    assert.equal(fallback.verdict, "NOTHING_BAD_FOUND", "nothing highlighted: the copied text was checked");
    console.log("ok 3b - highlighted text is checked first, copied text otherwise");

    // 4. Popup closes with Esc; evidence opens only on the configured server.
    await shown.page.keyboard.press("Escape");
    const visible = await app.evaluate(() => globalThis.__redflagged.windows.popup.isVisible());
    assert.equal(visible, false);
    console.log("ok 4 - Esc closes the popup");

    // 5. "Check a file…": a picture is sent as a photo and gets an answer.
    const picture = await app.evaluate(async (_electron, file) => globalThis.__redflagged.checker.checkFile(file), path.join(ROOT, "assets", "icon.png"));
    assert.ok(["DANGER", "NOT_SURE", "NOTHING_BAD_FOUND"].includes(picture.verdict));
    assert.notEqual(picture.headline, "");
    console.log("ok 5 - checked a picture file:", picture.headline);
    if (process.env.RF_E2E_SCREENSHOT) {
      await app.evaluate(async ({ clipboard }, scam) => {
        await clipboard.writeText(scam);
        return globalThis.__redflagged.checker.checkClipboard();
      }, SCAM);
      await (await popupText(app)).page.screenshot({ path: process.env.RF_E2E_SCREENSHOT });
    }

    // 6. Server down: the answer is "Not sure", never a clean result.
    const down = await app.evaluate(async ({ clipboard }) => {
      globalThis.__redflagged.settings.save({ server: "http://127.0.0.1:9" });
      await clipboard.writeText("Share your OTP now");
      return globalThis.__redflagged.checker.checkClipboard();
    });
    assert.equal(down.verdict, "NOT_SURE");
    assert.match(down.headline, /Not sure/);
    console.log("ok 6 - server down gives Not sure");
    await app.close();
    app = null;
    console.log("all desktop end-to-end checks passed");
  } finally {
    if (app) await app.close().catch(() => {});
    backend.kill();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
