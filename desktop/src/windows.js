"use strict";
// The two app windows: the small answer popup and the settings window. Both load local files only.

const path = require("node:path");
const { BrowserWindow, screen } = require("electron");

const PRELOAD = path.join(__dirname, "preload.js");
const RENDERER = path.join(__dirname, "renderer");

function secureWebPreferences() {
  return { preload: PRELOAD, contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true, spellcheck: false };
}

/** Blocks navigation away from our own files and any new windows. */
function lockDown(win) {
  win.webContents.on("will-navigate", (event) => event.preventDefault());
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.session.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
  return win;
}

class Windows {
  constructor() {
    this.popup = null;
    this.settings = null;
    this.lastView = null;
  }

  showView(view) {
    this.lastView = view;
    const win = this.popupWindow();
    const send = () => win.webContents.send("view", view);
    if (win.webContents.isLoading()) win.webContents.once("did-finish-load", send);
    else send();
    if (!win.isVisible()) win.showInactive();
    win.moveTop();
  }

  popupWindow() {
    if (this.popup && !this.popup.isDestroyed()) return this.popup;
    const area = screen.getPrimaryDisplay().workArea;
    const width = 380;
    const height = 300;
    this.popup = lockDown(
      new BrowserWindow({
        width,
        height,
        x: area.x + area.width - width - 16,
        y: area.y + 16,
        show: false,
        frame: false,
        resizable: false,
        alwaysOnTop: true,
        skipTaskbar: true,
        fullscreenable: false,
        title: "Red Flagged",
        webPreferences: secureWebPreferences(),
      }),
    );
    this.popup.setAlwaysOnTop(true, "floating");
    this.popup.loadFile(path.join(RENDERER, "popup.html"));
    return this.popup;
  }

  hidePopup() {
    if (this.popup && !this.popup.isDestroyed()) this.popup.hide();
  }

  openSettings(onClosed) {
    if (this.settings && !this.settings.isDestroyed()) {
      this.settings.show();
      this.settings.focus();
      return this.settings;
    }
    this.settings = lockDown(
      new BrowserWindow({
        width: 520,
        height: 720,
        title: "Red Flagged settings",
        show: false,
        webPreferences: secureWebPreferences(),
      }),
    );
    this.settings.setMenuBarVisibility(false);
    this.settings.loadFile(path.join(RENDERER, "settings.html"));
    this.settings.once("ready-to-show", () => this.settings.show());
    this.settings.on("closed", () => {
      this.settings = null;
      if (onClosed) onClosed();
    });
    return this.settings;
  }
}

module.exports = { Windows };
