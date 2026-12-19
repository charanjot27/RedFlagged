"use strict";
// A small client for the Red Flagged API, used to check destinations. Only the destination's origin
// is sent, never what the app sends. The device key is kept in ~/.redflagged/shield.json (owner-only).

const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

// Captured before Shield patches fetch: our own calls are never inspected.
const rawFetch = globalThis.fetch;

const DEFAULT_SERVER = "http://127.0.0.1:8080";

function defaultServer() {
  return (process.env.REDFLAGGED_SERVER || DEFAULT_SERVER).replace(/\/+$/, "");
}

function homeDir() {
  return process.env.REDFLAGGED_HOME || path.join(os.homedir(), ".redflagged");
}

class Client {
  constructor({ server, apiKey } = {}) {
    this.server = (server || defaultServer()).replace(/\/+$/, "");
    this.key = apiKey || process.env.REDFLAGGED_API_KEY || null;
  }

  cacheFile() {
    return path.join(homeDir(), "shield.json");
  }

  loadCache() {
    try {
      return JSON.parse(fs.readFileSync(this.cacheFile(), "utf8"));
    } catch {
      return {};
    }
  }

  async apiKey() {
    if (this.key) return this.key;
    const cached = (this.loadCache().keys || {})[this.server];
    if (cached) return (this.key = cached);
    const data = await this.request("POST", "/v1/devices", {}, false);
    const cache = this.loadCache();
    cache.keys = { ...(cache.keys || {}), [this.server]: data.api_key };
    fs.mkdirSync(path.dirname(this.cacheFile()), { recursive: true });
    fs.writeFileSync(this.cacheFile(), JSON.stringify(cache), { mode: 0o600 });
    return (this.key = data.api_key);
  }

  /** Sends one item and waits for the answer: { verdict, reply, jobId }. */
  async check(body, { waitMs = 90_000, language = "en" } = {}) {
    const submitted = await this.request("POST", "/v1/checks", { language, ...body });
    const jobId = String(submitted.job_id || "");
    const deadline = Date.now() + waitMs;
    let delay = 1000;
    for (;;) {
      const data = await this.request("GET", `/v1/checks/${encodeURIComponent(jobId)}?language=${language}`);
      if (data.status === "DONE" && data.outcome) {
        return { jobId, verdict: String(data.outcome.verdict || "NOT_SURE"), reply: data.reply || "" };
      }
      if (Date.now() + delay > deadline) throw new Error("the check did not finish in time");
      await new Promise((r) => setTimeout(r, delay));
      delay = Math.min(delay + 500, 4000);
    }
  }

  /**
   * "DANGER" if the address itself is a known trick (look-alike, private network), else the server's
   * verdict. Uses the quick address-only check when the server has it, the full check otherwise.
   * Only the address is sent.
   */
  async destinationVerdict(url) {
    let quick;
    try {
      quick = await this.request("GET", `/v1/links/quick?url=${encodeURIComponent(url)}`);
    } catch (error) {
      if (error.status !== 404 && error.status !== 503) throw error;
      return (await this.check({ type: "link", url })).verdict;
    }
    return quick.warn ? "DANGER" : String(quick.verdict || "NOT_SURE");
  }

  async request(method, pathname, body, auth = true) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (auth) headers["X-Api-Key"] = await this.apiKey();
    let resp;
    try {
      resp = await rawFetch(this.server + pathname, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: AbortSignal.timeout(15_000),
      });
    } catch {
      throw new Error(`could not reach Red Flagged at ${this.server}`);
    }
    if (!resp.ok) {
      if (resp.status === 401 && auth) this.key = null;
      const error = new Error(`Red Flagged server answered ${resp.status}`);
      error.status = resp.status;
      throw error;
    }
    return resp.json();
  }
}

module.exports = { Client, defaultServer, rawFetch };
