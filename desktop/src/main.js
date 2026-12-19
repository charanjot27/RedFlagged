"use strict";
// Red Flagged desktop: a menu-bar / tray app. Highlight or copy anything, press the shortcut, see the answer.

const path = require("node:path");
const {
  app,
  clipboard,
  dialog,
  globalShortcut,
  ipcMain,
  Menu,
  nativeImage,
  safeStorage,
  shell,
  systemPreferences,
  Tray,
} = require("electron");
const { Api } = require("./lib/api");
const { KeyStore } = require("./lib/keystore");
const { SettingsStore } = require("./lib/settings");
const { FILE_FILTERS } = require("./lib/types");
const { Checker } = require("./checker");
const { LinkWatcher } = require("./linkwatch");
const { SelectionReader } = require("./selection");
const { Windows } = require("./windows");

if (process.env.RF_USER_DATA) app.setPath("userData", process.env.RF_USER_DATA); // tests and portable use
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) app.quit();

const isMac = process.platform === "darwin";
const ASSETS = path.join(__dirname, "..", "assets");

let tray = null;
let settings;
let keys;
let windows;
let checker;
let watcher;
let shortcutOk = false;

function shortcutLabel(accelerator) {
  return accelerator.replace("CommandOrControl", isMac ? "⌘" : "Ctrl").replace(/\+/g, isMac ? "" : "+").replace("Shift", isMac ? "⇧" : "Shift");
}

function registerShortcut(accelerator) {
  globalShortcut.unregisterAll();
  try {
    shortcutOk = globalShortcut.register(accelerator, () => checker.checkSelectionOrClipboard());
  } catch {
    shortcutOk = false;
  }
  return shortcutOk;
}

/**
 * Mac: pressing Copy for the user needs the Accessibility permission. The first time we ask macOS
 * to show its own prompt; until it is granted, the shortcut checks what was copied instead.
 */
function macAccessibilityGranted() {
  if (!isMac) return true;
  if (systemPreferences.isTrustedAccessibilityClient(false)) return true;
  const current = settings.load();
  if (current.checkSelection && !current.askedAccessibility) {
    settings.save({ askedAccessibility: true });
    systemPreferences.isTrustedAccessibilityClient(true); // opens the system prompt once
  }
  return false;
}

function applySettings(current) {
  registerShortcut(current.shortcut);
  watcher.setEnabled(current.watchLinks && current.consented);
  if (isMac || process.platform === "win32") app.setLoginItemSettings({ openAtLogin: current.openAtLogin });
  buildTrayMenu(current);
}

function openSettings() {
  if (isMac) app.dock.show();
  windows.openSettings(() => {
    if (isMac) app.dock.hide();
  });
}

async function checkFile() {
  const result = await dialog.showOpenDialog({ title: "Check a file with Red Flagged", properties: ["openFile"], filters: FILE_FILTERS });
  if (!result.canceled && result.filePaths[0]) await checker.checkFile(result.filePaths[0]);
}

function buildTrayMenu(current) {
  if (!tray) return;
  const what = current.checkSelection ? "Check highlighted or copied" : "Check copied";
  const label = shortcutOk ? `${what} (${shortcutLabel(current.shortcut)})` : what;
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label, click: () => checker.checkSelectionOrClipboard() },
      { label: "Check a file…", click: () => checkFile() },
      { type: "separator" },
      { label: "Settings…", click: () => openSettings() },
      { label: "Quit Red Flagged", role: "quit" },
    ]),
  );
}

function createTray() {
  const icon = nativeImage.createFromPath(path.join(ASSETS, isMac ? "trayTemplate.png" : "tray.png"));
  if (isMac) icon.setTemplateImage(true);
  tray = new Tray(icon);
  tray.setToolTip("Red Flagged: copy something, then press the shortcut");
}

/** Only our own windows (local files) may call the app. */
function fromOurWindow(event) {
  const url = event.senderFrame ? event.senderFrame.url : "";
  return url.startsWith("file://");
}

/** Opens the evidence page only on the configured server. */
function openEvidence(url) {
  let target;
  let server;
  try {
    target = new URL(url);
    server = new URL(settings.load().server);
  } catch {
    return;
  }
  if ((target.protocol === "https:" || target.protocol === "http:") && target.origin === server.origin) {
    shell.openExternal(target.toString());
  }
}

function registerIpc() {
  ipcMain.on("popup:close", (event) => fromOurWindow(event) && windows.hidePopup());
  ipcMain.on("popup:evidence", (event) => {
    if (fromOurWindow(event) && windows.lastView) openEvidence(windows.lastView.evidenceUrl);
  });
  ipcMain.on("check:clipboard", (event) => fromOurWindow(event) && checker.checkClipboard());
  ipcMain.handle("settings:get", (event) => {
    if (!fromOurWindow(event)) throw new Error("not allowed");
    return { ...settings.load(), shortcutOk, platform: process.platform };
  });
  ipcMain.handle("settings:save", (event, changes) => {
    if (!fromOurWindow(event)) throw new Error("not allowed");
    const before = settings.load();
    const next = settings.save(changes);
    if (next.server !== before.server) keys.set(null); // a different server needs its own device key
    applySettings(next);
    return { ...next, shortcutOk, platform: process.platform };
  });
}

app.whenReady().then(() => {
  if (!gotLock) return;
  if (isMac) app.dock.hide();
  const dir = app.getPath("userData");
  settings = new SettingsStore(dir);
  keys = new KeyStore(dir, safeStorage);
  windows = new Windows();
  const api = new Api({ server: () => settings.load().server, keys });
  const selection = new SelectionReader({
    platform: process.platform,
    clipboard,
    mayPressKeys: macAccessibilityGranted,
  });
  checker = new Checker({
    api,
    settings: () => settings.load(),
    show: (view) => windows.showView(view),
    needConsent: () => openSettings(),
    selection,
  });
  watcher = new LinkWatcher((text) => checker.checkText(text));
  registerIpc();
  createTray();
  const current = settings.load();
  applySettings(current);
  if (!current.consented) openSettings();
  if (process.env.RF_E2E === "1") globalThis.__redflagged = { api, checker, windows, settings, selection };
});

app.on("second-instance", () => openSettings());
app.on("window-all-closed", () => {}); // keep running in the tray
app.on("will-quit", () => globalShortcut.unregisterAll());
