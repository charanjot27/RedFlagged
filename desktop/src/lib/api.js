"use strict";
// The Red Flagged API: sign this computer up once, send an item, wait for the server's answer.

class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function pollDelays(totalMs) {
  const delays = [];
  let spent = 0;
  let next = 1000;
  while (spent + next <= totalMs) {
    delays.push(next);
    spent += next;
    next = Math.min(next + 500, 4000);
  }
  return delays;
}

class Api {
  /**
   * @param {object} options
   * @param {() => string} options.server  the server address, e.g. https://abc.execute-api...
   * @param {{get(): string|null, set(key: string|null): void}} options.keys  where the device key lives
   * @param {typeof fetch} [options.fetch]
   * @param {(ms: number) => Promise<void>} [options.sleep]
   */
  constructor({ server, keys, fetch: fetchImpl = globalThis.fetch, sleep }) {
    this.server = server;
    this.keys = keys;
    this.fetch = fetchImpl;
    this.sleep = sleep || ((ms) => new Promise((r) => setTimeout(r, ms)));
  }

  async deviceKey() {
    const saved = this.keys.get();
    if (saved) return saved;
    const data = await this.request("POST", "/v1/devices", {}, false);
    if (typeof data.api_key !== "string" || !data.api_key) throw new ApiError(0, "no device key");
    this.keys.set(data.api_key);
    return data.api_key;
  }

  async request(method, path, body, auth = true) {
    const headers = { Accept: "application/json" };
    if (auth) headers["X-Api-Key"] = await this.deviceKey();
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const resp = await this.fetch(this.server() + path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(30000),
    });
    const data = await resp.json().catch(() => ({}));
    if (resp.status === 401 && auth) this.keys.set(null); // removed on the server: sign up again next time
    if (!resp.ok) throw new ApiError(resp.status, data.error || `HTTP ${resp.status}`);
    return data;
  }

  /** Sends one request body (see lib/types.js) and waits for the answer. */
  async check(body, { totalMs = 120000 } = {}) {
    const submitted = await this.request("POST", "/v1/checks", body);
    const jobId = String(submitted.job_id || "");
    if (!/^[A-Za-z0-9_-]+$/.test(jobId)) throw new ApiError(0, "bad job id");
    const language = encodeURIComponent(body.language || "en");
    for (const delay of [0, ...pollDelays(totalMs)]) {
      if (delay) await this.sleep(delay);
      const data = await this.request("GET", `/v1/checks/${jobId}?language=${language}`);
      if (data.status === "DONE" && data.outcome) {
        return {
          jobId,
          verdict: data.outcome.verdict,
          reply: data.reply,
          evidenceUrl: evidenceUrl(this.server(), jobId, data.evidence_path),
        };
      }
    }
    throw new ApiError(0, "the check did not finish in time");
  }
}

/** The server's read-only evidence link when it gives one (no key needed), else the plain page. */
function evidenceUrl(server, jobId, path) {
  const safe = typeof path === "string" && /^evidence\.html\?job=[A-Za-z0-9_-]+&view=[0-9]+\.[0-9a-f]+$/.test(path);
  return safe ? `${server}/${path}` : `${server}/evidence.html?job=${jobId}`;
}

module.exports = { Api, ApiError, pollDelays, evidenceUrl };
