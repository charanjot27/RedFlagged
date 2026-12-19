"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { KeyStore } = require("../src/lib/keystore");

const fakeSafe = {
  isEncryptionAvailable: () => true,
  encryptString: (s) => Buffer.from([...Buffer.from(s)].map((b) => b ^ 0x5a)),
  decryptString: (b) => Buffer.from([...b].map((x) => x ^ 0x5a)).toString(),
};

test("the key is encrypted when the system offers it", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rf-key-"));
  new KeyStore(dir, fakeSafe).set("rf_secret");
  const raw = fs.readFileSync(path.join(dir, "device-key"));
  assert.equal(raw.includes("rf_secret"), false);
  assert.equal(new KeyStore(dir, fakeSafe).get(), "rf_secret");
});

test("without encryption it is a private file; clearing removes it", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rf-key-"));
  const store = new KeyStore(dir, null);
  store.set("rf_plain");
  if (process.platform !== "win32") assert.equal(fs.statSync(store.file).mode & 0o777, 0o600);
  assert.equal(new KeyStore(dir, null).get(), "rf_plain");
  store.set(null);
  assert.equal(fs.existsSync(store.file), false);
  assert.equal(new KeyStore(dir, null).get(), null);
});
