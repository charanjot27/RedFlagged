"use strict";
// The device key, kept in the app's own folder: encrypted by the system keychain when available.

const fs = require("node:fs");
const path = require("node:path");

class KeyStore {
  /**
   * @param {string} dir  the app's userData folder
   * @param {{isEncryptionAvailable(): boolean, encryptString(s: string): Buffer, decryptString(b: Buffer): string}|null} safeStorage
   */
  constructor(dir, safeStorage) {
    this.file = path.join(dir, "device-key");
    this.safe = safeStorage;
    this.cached = undefined;
  }

  encrypted() {
    try {
      return Boolean(this.safe && this.safe.isEncryptionAvailable());
    } catch {
      return false;
    }
  }

  get() {
    if (this.cached !== undefined) return this.cached;
    try {
      const raw = fs.readFileSync(this.file);
      const [kind, payload] = [raw.subarray(0, 4).toString(), raw.subarray(4)];
      this.cached = kind === "enc:" && this.encrypted() ? this.safe.decryptString(payload) : kind === "txt:" ? payload.toString() : null;
    } catch {
      this.cached = null;
    }
    return this.cached;
  }

  set(key) {
    this.cached = key || null;
    if (!key) {
      fs.rmSync(this.file, { force: true });
      return;
    }
    const data = this.encrypted()
      ? Buffer.concat([Buffer.from("enc:"), this.safe.encryptString(key)])
      : Buffer.from(`txt:${key}`);
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    fs.writeFileSync(this.file, data, { mode: 0o600 });
  }
}

module.exports = { KeyStore };
