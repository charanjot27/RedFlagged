"use strict";
// Reads the text the user has highlighted in any app, so the shortcut works without copying first.
//
// Linux has a "selection" clipboard that always holds highlighted text: we just read it.
// Mac and Windows have none, so we press the system's Copy for the user, read the text, and put the
// clipboard back exactly as it was. On a Mac this needs the Accessibility permission (asked once).

const { execFile } = require("node:child_process");

const KEY_RELEASE_MS = 200; // the user is still letting go of the shortcut keys
const COPY_WAIT_MS = 600;
const POLL_MS = 50;

const COPY_COMMANDS = {
  darwin: ["osascript", ["-e", 'tell application "System Events" to keystroke "c" using command down']],
  win32: [
    "powershell.exe",
    [
      "-NoProfile",
      "-NonInteractive",
      "-Command",
      "Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.SendKeys]::SendWait('^c')",
    ],
  ],
};

function runCopy(platform, exec = execFile) {
  const command = COPY_COMMANDS[platform];
  if (!command) return Promise.reject(new Error(`no copy command for ${platform}`));
  return new Promise((resolve, reject) => {
    exec(command[0], command[1], { timeout: 3000, windowsHide: true }, (error) => (error ? reject(error) : resolve()));
  });
}

class SelectionReader {
  /**
   * @param {object} deps
   * @param {string} deps.platform  process.platform
   * @param {object} deps.clipboard  Electron's clipboard (read, write, readText, clear, selection)
   * @param {() => boolean} deps.mayPressKeys  Mac: is the Accessibility permission granted?
   * @param {() => Promise<void>} [deps.pressCopy]
   * @param {(ms: number) => Promise<void>} [deps.sleep]
   */
  constructor({ platform, clipboard, mayPressKeys, pressCopy, sleep }) {
    this.platform = platform;
    this.clipboard = clipboard;
    this.mayPressKeys = mayPressKeys || (() => true);
    this.pressCopy = pressCopy || (() => runCopy(platform));
    this.sleep = sleep || ((ms) => new Promise((r) => setTimeout(r, ms)));
  }

  /** The highlighted text, or null when nothing is highlighted or we may not read it. */
  async read() {
    if (this.platform === "linux") {
      const selection = this.clipboard.selection;
      const text = selection ? await selection.readText() : "";
      return clean(text);
    }
    if (!COPY_COMMANDS[this.platform] || !this.mayPressKeys()) return null;

    const saved = await this.clipboard.read().catch(() => null);
    try {
      await this.clipboard.clear();
      await this.sleep(KEY_RELEASE_MS);
      await this.pressCopy();
      for (let waited = 0; waited <= COPY_WAIT_MS; waited += POLL_MS) {
        const text = clean(await this.clipboard.readText());
        if (text) return text;
        await this.sleep(POLL_MS);
      }
      return null;
    } catch {
      return null;
    } finally {
      await this.restore(saved);
    }
  }

  async restore(saved) {
    try {
      if (saved && saved.length) await this.clipboard.write(saved);
      else await this.clipboard.clear();
    } catch {
      // Restoring is best effort: never let it hide the answer.
    }
  }
}

function clean(text) {
  return typeof text === "string" && text.trim() ? text.trim() : null;
}

module.exports = { COPY_COMMANDS, SelectionReader, runCopy };
