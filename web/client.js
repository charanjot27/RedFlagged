// Talking to the Red Flagged API from a web page: this browser's own device key, errors in plain words.
(function () {
  "use strict";

  const cfg = window.REDFLAGGED || {};
  const base = cfg.apiBase || "";
  const KEY = "redflagged-key";

  class ApiError extends Error {
    constructor(status, message, code) {
      super(message);
      this.status = status;
      this.code = code || "";
    }
  }

  async function deviceKey() {
    const saved = localStorage.getItem(KEY);
    if (saved) return saved;
    const resp = await fetch(base + "/v1/devices", { method: "POST" });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new ApiError(resp.status, data.error || "Could not reach Red Flagged.", data.code);
    localStorage.setItem(KEY, data.api_key);
    return data.api_key;
  }

  async function call(path, options = {}) {
    const send = async (key) =>
      fetch(base + path, { ...options, headers: { ...(options.headers || {}), "X-Api-Key": key } });
    let resp = await send(await deviceKey());
    if (resp.status === 401) {
      // The key was removed on the server: sign up again, once.
      localStorage.removeItem(KEY);
      resp = await send(await deviceKey());
    }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new ApiError(resp.status, data.error || "Something went wrong.", data.code);
    return data;
  }

  async function health() {
    const resp = await fetch(base + "/v1/health", { cache: "no-store" });
    return resp.json();
  }

  window.RF_API = { call, deviceKey, health, ApiError, base };
})();
