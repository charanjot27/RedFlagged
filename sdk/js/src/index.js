"use strict";
// Red Flagged Shield for Node.js: add one line, see what your app is about to leak.
//
//   require("@redflagged/shield").protect();                 // warn on stderr
//   require("@redflagged/shield").protect({ mode: "block" }); // refuse to send
//
// Watches http.request / https.request / http.get / https.get and global fetch. Everything is
// checked before a byte is sent. Payloads never leave the machine because of Shield.

const http = require("node:http");
const https = require("node:https");
const { Client, defaultServer, rawFetch } = require("./api");
const { atLeast, hostMatches, isLocal, MAX_SCAN_CHARS, scanRequest } = require("./detectors");

const MODES = ["warn", "block", "log"];

class DataLeakBlocked extends Error {
  constructor(event) {
    super(event.message);
    this.name = "DataLeakBlocked";
    this.event = event;
  }
}

function describe(event) {
  const items = event.findings.slice(0, 4).map((f) => `${f.label} (${f.preview}) in ${f.where}`);
  const more = event.findings.length > 4 ? ` and ${event.findings.length - 4} more` : "";
  const action = event.blocked ? "BLOCKED" : "sent (warn mode)";
  return `🚩 Red Flagged Shield: ${items.join(", ")}${more} → ${event.host} [${action}]`;
}

class Guard {
  constructor(options) {
    const { mode = "warn", allowHosts = [], onEvent = null, checkDestinations = false, server, apiKey } = options;
    if (!MODES.includes(mode)) throw new TypeError(`mode must be one of ${MODES.join(", ")}`);
    this.mode = mode;
    this.allowHosts = [...allowHosts];
    this.onEvent = onEvent;
    this.minSeverity = options.minSeverity || "medium";
    this.stream = options.stream || process.stderr;
    this.events = [];
    this.destinations = checkDestinations ? new DestinationChecker(this, { server: server || defaultServer(), apiKey }) : null;
  }

  allowedHost(host) {
    return !host || isLocal(host) || hostMatches(host, this.allowHosts);
  }

  /** Throws DataLeakBlocked in block mode; otherwise only reports. */
  inspect({ library, method, url, host, headers = [], body = "" }) {
    host = String(host || "").toLowerCase().replace(/^\[|\]$/g, "");
    if (this.allowedHost(host)) return;
    const findings = atLeast(scanRequest(host, url, headers, body), this.minSeverity);
    if (this.destinations) {
      this.destinations.note(host, url.startsWith("http:") ? "http" : "https");
      if (this.destinations.verdict(host) === "DANGER") {
        findings.push({ kind: "dangerous_destination", severity: "high", where: "destination", preview: host, host, label: "dangerous destination" });
      }
    }
    if (!findings.length) return;
    const blocked = this.mode === "block";
    const event = { host, method: String(method || "GET").toUpperCase(), url: url.split("?")[0], findings, mode: this.mode, blocked, library };
    event.message = describe(event);
    this.report(event);
    if (blocked) throw new DataLeakBlocked(event);
  }

  report(event) {
    this.events.push(event);
    if (this.mode !== "log") this.notice(event.message);
    if (this.onEvent) {
      try {
        this.onEvent(event);
      } catch {
        // a failing callback must never break the app
      }
    }
  }

  notice(text) {
    try {
      this.stream.write(`${text}\n`);
    } catch {
      // a closed stream must never break the app
    }
  }
}

class DestinationChecker {
  constructor(guard, { server, apiKey }) {
    this.guard = guard;
    this.client = new Client({ server, apiKey });
    this.serverHost = new URL(this.client.server).hostname.toLowerCase();
    this.seen = new Map();
    this.pending = [];
  }

  verdict(host) {
    return this.seen.get(host);
  }

  note(host, scheme) {
    if (!host || host === this.serverHost || isLocal(host) || this.seen.has(host)) return;
    this.seen.set(host, "pending");
    const job = this.client
      .destinationVerdict(`${scheme}://${host}/`)
      .then((verdict) => {
        this.seen.set(host, verdict);
        if (verdict === "DANGER") {
          const finding = { kind: "dangerous_destination", severity: "high", where: "destination", preview: host, host, label: "dangerous destination" };
          const event = { host, method: "", url: `${scheme}://${host}/`, findings: [finding], mode: this.guard.mode, blocked: false, library: "destinations" };
          event.message = describe(event);
          this.guard.report(event);
        }
      })
      .catch((error) => {
        this.seen.set(host, "error");
        this.guard.notice(`🚩 Red Flagged Shield: could not check ${host} (${error.message}); continuing.`);
      });
    this.pending.push(job);
  }

  async wait() {
    await Promise.allSettled(this.pending);
  }
}

// ---------------------------------------------------------------------------------------------
// Hooks

let active = null;
const originals = [];

function patch(owner, name, make) {
  if (originals.some((o) => o.owner === owner && o.name === name)) return;
  const original = owner[name];
  originals.push({ owner, name, original });
  owner[name] = make(original);
}

function unpatchAll() {
  for (const { owner, name, original } of originals.splice(0)) owner[name] = original;
}

function headerPairs(headers) {
  if (!headers) return [];
  if (typeof headers.entries === "function" && !Array.isArray(headers)) return [...headers.entries()].map(([k, v]) => [k, String(v)]);
  if (Array.isArray(headers)) return headers.map(([k, v]) => [k, String(v)]);
  return Object.entries(headers).map(([k, v]) => [k, Array.isArray(v) ? v.join(", ") : String(v)]);
}

/** url, host and method for http(s).request(url[, options][, cb]) or (options[, cb]). */
function requestTarget(args, scheme) {
  let url = null;
  let options = {};
  if (typeof args[0] === "string" || args[0] instanceof URL) {
    url = new URL(String(args[0]));
    if (args[1] && typeof args[1] === "object") options = args[1];
  } else if (args[0] && typeof args[0] === "object") {
    options = args[0];
  }
  const protocol = options.protocol || (url ? url.protocol : `${scheme}:`);
  const host = options.hostname || (options.host ? String(options.host).replace(/:\d+$/, "") : null) || (url ? url.hostname : "localhost");
  const pathPart = options.path || (url ? url.pathname + url.search : "/");
  return {
    host,
    url: `${protocol}//${host}${pathPart}`,
    method: options.method || "GET",
    headers: headerPairs(options.headers),
  };
}

function chunkText(chunk) {
  if (chunk == null || typeof chunk === "function") return "";
  if (typeof chunk === "string") return chunk.slice(0, MAX_SCAN_CHARS);
  if (chunk instanceof Uint8Array) return Buffer.from(chunk.buffer, chunk.byteOffset, Math.min(chunk.byteLength, MAX_SCAN_CHARS)).toString("utf8");
  return "";
}

function wrapNodeRequest(scheme) {
  return (original) =>
    function request(...args) {
      const guard = active;
      if (!guard) return original.apply(this, args);
      const target = requestTarget(args, scheme);
      guard.inspect({ library: `node:${scheme}`, ...target }); // url and headers, before anything is sent
      const req = original.apply(this, args);
      const write = req.write;
      const end = req.end;
      const checkBody = (chunk) => {
        const text = chunkText(chunk);
        if (!text) return true;
        try {
          guard.inspect({ library: `node:${scheme}`, ...target, headers: [], url: target.url.split("?")[0], body: text });
          return true;
        } catch (error) {
          req.destroy(error); // headers are sent with the first chunk, so nothing has left yet
          return false;
        }
      };
      req.write = function patchedWrite(chunk, ...rest) {
        return checkBody(chunk) ? write.call(this, chunk, ...rest) : false;
      };
      req.end = function patchedEnd(chunk, ...rest) {
        if (typeof chunk !== "function" && chunk != null && !checkBody(chunk)) return this;
        return end.call(this, chunk, ...rest);
      };
      return req;
    };
}

function wrapNodeGet(mod) {
  return () =>
    function get(...args) {
      const req = mod.request(...args);
      req.end();
      return req;
    };
}

async function fetchBodyText(input, init) {
  const body = init && init.body !== undefined ? init.body : null;
  if (body == null) {
    if (typeof Request !== "undefined" && input instanceof Request && input.body) {
      try {
        return (await input.clone().text()).slice(0, MAX_SCAN_CHARS);
      } catch {
        return "";
      }
    }
    return "";
  }
  if (typeof body === "string") return body.slice(0, MAX_SCAN_CHARS);
  if (body instanceof URLSearchParams) return body.toString();
  if (body instanceof ArrayBuffer) return Buffer.from(body).toString("utf8", 0, MAX_SCAN_CHARS);
  if (ArrayBuffer.isView(body)) return chunkText(new Uint8Array(body.buffer, body.byteOffset, body.byteLength));
  if (typeof Blob !== "undefined" && body instanceof Blob) return body.size <= MAX_SCAN_CHARS ? body.text() : "";
  if (typeof FormData !== "undefined" && body instanceof FormData) {
    return [...body.entries()].filter(([, v]) => typeof v === "string").map(([k, v]) => `${k}=${v}`).join("&");
  }
  return ""; // streams are not read: reading them would change what the app sends
}

function wrapFetch(original) {
  return async function fetch(input, init) {
    const guard = active;
    if (!guard) return original(input, init);
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const method = (init && init.method) || (input && input.method) || "GET";
    const headers = headerPairs(new Headers((init && init.headers) || (input && input.headers) || {}));
    guard.inspect({ library: "fetch", method, url, host: new URL(url).hostname, headers, body: await fetchBodyText(input, init) });
    return original(input, init);
  };
}

function install() {
  patch(http, "request", wrapNodeRequest("http"));
  patch(https, "request", wrapNodeRequest("https"));
  patch(http, "get", wrapNodeGet(http));
  patch(https, "get", wrapNodeGet(https));
  if (typeof globalThis.fetch === "function") patch(globalThis, "fetch", wrapFetch);
}

/** Start watching outgoing requests. Calling it again replaces the previous settings. */
function protect(options = {}) {
  const guard = new Guard(options);
  install();
  active = guard;
  return {
    guard,
    get events() {
      return [...guard.events];
    },
    waitForDestinationChecks: () => (guard.destinations ? guard.destinations.wait() : Promise.resolve()),
    stop() {
      if (active === guard) {
        active = null;
        unpatchAll();
      }
    },
  };
}

/** Turns Shield on from REDFLAGGED_SHIELD=warn|block|log (and _ALLOW, _DESTINATIONS). */
function protectFromEnv(env = process.env) {
  let mode = String(env.REDFLAGGED_SHIELD || "").trim().toLowerCase();
  if (["", "0", "off", "false", "no"].includes(mode)) return null;
  if (["1", "on", "true", "yes"].includes(mode)) mode = "warn";
  const allowHosts = String(env.REDFLAGGED_SHIELD_ALLOW || "").split(",").map((h) => h.trim()).filter(Boolean);
  const checkDestinations = ["1", "true", "yes", "on"].includes(String(env.REDFLAGGED_SHIELD_DESTINATIONS || "").toLowerCase());
  return protect({ mode, allowHosts, checkDestinations });
}

function isActive() {
  return active !== null;
}

module.exports = { DataLeakBlocked, isActive, protect, protectFromEnv, rawFetch };
