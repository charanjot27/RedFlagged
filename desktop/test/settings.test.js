"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { DEFAULTS, SettingsStore, validate } = require("../src/lib/settings");

test("defaults are safe: no consent, nothing watched", () => {
  assert.equal(DEFAULTS.consented, false);
  assert.equal(DEFAULTS.watchLinks, false);
  assert.deepEqual(validate({}), DEFAULTS);
});

test("bad values are refused by name", () => {
  assert.throws(() => validate({ language: "fr" }), /language/);
  assert.throws(() => validate({ server: "ftp://x" }), /server/);
  assert.throws(() => validate({ server: "https://user:pw@x.example" }), /server/);
  assert.throws(() => validate({ server: "not a url" }), /server/);
  assert.throws(() => validate({ shortcut: "R" }), /shortcut/);
  assert.throws(() => validate({ shortcut: "Shift+Hello" }), /shortcut/);
});

test("server address is tidied and unknown keys dropped", () => {
  const out = validate({ server: "https://abc.example/prod/", extra: 1, watchLinks: "yes" });
  assert.equal(out.server, "https://abc.example/prod");
  assert.equal(out.watchLinks, false);
  assert.equal("extra" in out, false);
  assert.equal(validate({ shortcut: "CommandOrControl+Shift+F5" }).shortcut, "CommandOrControl+Shift+F5");
});

test("settings are saved privately and survive a broken file", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rf-settings-"));
  const store = new SettingsStore(dir);
  assert.equal(store.save({ consented: true, language: "hi" }).language, "hi");
  assert.equal(store.load().consented, true);
  if (process.platform !== "win32") assert.equal(fs.statSync(store.file).mode & 0o777, 0o600);
  fs.writeFileSync(store.file, "{broken");
  assert.deepEqual(store.load(), DEFAULTS);
  assert.throws(() => store.save({ language: "xx" }), /language/);
});
