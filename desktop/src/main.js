"use strict";
// Red Flagged desktop: a menu-bar / tray app. Copy anything, press the shortcut, see the answer.

const path = require("node:path");
const { app, dialog, globalShortcut, ipcMain, Menu, nativeImage, safeStorage, shell, Tray } = require("electron");
const { Api } = require("./lib/api");
const { KeyStore } = require("./lib/keystore");
const { SettingsStore } = require("./lib/settings");
const { FILE_FILTERS } = require("./lib/types");
const { Checker } = require("./checker");
const { LinkWatcher } = require("./linkwatch");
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
    shortcutOk = globalShortcut.register(accelerator, () => checker.checkClipboard());
  } catch {
    shortcutOk = false;
  }
  return shortcutOk;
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
  const label = shortcutOk ? `Check copied (${shortcutLabel(current.shortcut)})` : "Check copied";
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label, click: () => checker.checkClipboard() },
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
  checker = new Checker({
    api,
    settings: () => settings.load(),
    show: (view) => windows.showView(view),
    needConsent: () => openSettings(),
  });
  watcher = new LinkWatcher((text) => checker.checkText(text));
  registerIpc();
  createTray();
  const current = settings.load();
  applySettings(current);
  if (!current.consented) openSettings();
  if (process.env.RF_E2E === "1") globalThis.__redflagged = { api, checker, windows, settings };
});

app.on("second-instance", () => openSettings());
app.on("window-all-closed", () => {}); // keep running in the tray
app.on("will-quit", () => globalShortcut.unregisterAll());
