"use strict";
// Settings kept in the app's own folder. Nothing is sent anywhere until the user agrees.

const fs = require("node:fs");
const path = require("node:path");

const LANGUAGES = ["en", "hi", "pa", "hinglish"];
const DEFAULT_SHORTCUT = "CommandOrControl+Shift+R";
const DEFAULTS = Object.freeze({
  consented: false,
  language: "en",
  server: "http://127.0.0.1:8080",
  shortcut: DEFAULT_SHORTCUT,
  watchLinks: false,
  openAtLogin: false,
  checkSelection: true,
  askedAccessibility: false,
});

const ACCELERATOR = /^(?:(?:CommandOrControl|CmdOrCtrl|Command|Cmd|Control|Ctrl|Alt|Option|Shift|Super)\+){1,3}(?:[A-Z0-9]|F(?:[1-9]|1[0-2]))$/;

/** Checks and cleans one settings object. Throws a RangeError naming the bad field. */
function validate(input) {
  const out = { ...DEFAULTS, ...(input || {}) };
  if (!LANGUAGES.includes(out.language)) throw new RangeError("language");
  let url;
  try {
    url = new URL(String(out.server).trim());
  } catch {
    throw new RangeError("server");
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") throw new RangeError("server");
  if (url.username || url.password) throw new RangeError("server");
  out.server = url.origin + url.pathname.replace(/\/+$/, "");
  if (!ACCELERATOR.test(String(out.shortcut))) throw new RangeError("shortcut");
  for (const key of ["consented", "watchLinks", "openAtLogin", "checkSelection", "askedAccessibility"]) {
    out[key] = out[key] === true;
  }
  return Object.fromEntries(Object.keys(DEFAULTS).map((k) => [k, out[k]]));
}

class SettingsStore {
  constructor(dir) {
    this.file = path.join(dir, "settings.json");
  }

  load() {
    try {
      return validate(JSON.parse(fs.readFileSync(this.file, "utf8")));
    } catch {
      return { ...DEFAULTS };
    }
  }

  save(changes) {
    const next = validate({ ...this.load(), ...changes });
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    fs.writeFileSync(this.file, JSON.stringify(next, null, 2), { mode: 0o600 });
    return next;
  }
}

module.exports = { DEFAULTS, DEFAULT_SHORTCUT, LANGUAGES, SettingsStore, validate };
