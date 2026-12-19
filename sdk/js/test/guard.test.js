"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const fs = require("node:fs");
const { execFileSync } = require("node:child_process");
const shield = require("../src/index");

// A local server that records what reaches it. Requests go to 127.0.0.1 but carry a "remote" host
// name via the Host-less options form, so the guard treats them as leaving the machine.
function recorder() {
  const received = [];
  const server = http.createServer((req, res) => {
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
      received.push({ method: req.method, url: req.url, body });
      res.end("{}");
    });
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve({ server, received, port: server.address().port })));
}

const sink = () => ({ lines: [], write(t) { this.lines.push(t); } });

function lookupToLocal(hostname, options, cb) {
  // every *.example name resolves to 127.0.0.1 (so tests never leave the machine)
  if (typeof options === "function") cb = options;
  if (options && options.all) return cb(null, [{ address: "127.0.0.1", family: 4 }]);
  cb(null, "127.0.0.1", 4);
}

function post(port, body, host = "api.partner.example") {
  return new Promise((resolve, reject) => {
    const req = http.request({ hostname: host, port, path: "/upload", method: "POST", lookup: lookupToLocal }, (res) => {
      res.resume();
      res.on("end", () => resolve(res.statusCode));
    });
    req.on("error", reject);
    req.end(body);
  });
}

test("warn mode reports and still sends; previews only", async () => {
  const { server, received, port } = await recorder();
  const stream = sink();
  const events = [];
  const handle = shield.protect({ mode: "warn", onEvent: (e) => events.push(e), stream });
  try {
    assert.equal(await post(port, "pan=ABCPE1234F"), 200);
  } finally {
    handle.stop();
    server.close();
  }
  assert.equal(received.length, 1);
  assert.equal(events.length, 1);
  assert.equal(events[0].findings[0].kind, "pan");
  assert.match(stream.lines.join(""), /PAN number \(ABCP…4F\) in body → api\.partner\.example \[sent \(warn mode\)\]/);
  assert.ok(!stream.lines.join("").includes("ABCPE1234F"));
});

test("block mode: body leak destroys the request before anything is sent", async () => {
  const { server, received, port } = await recorder();
  const handle = shield.protect({ mode: "block", stream: sink() });
  try {
    await assert.rejects(post(port, "card=4111111111111111&cvv=123"), (e) => e instanceof shield.DataLeakBlocked);
  } finally {
    handle.stop();
    server.close();
  }
  assert.equal(received.length, 0);
});

test("block mode: secret in the URL throws before the request exists", async () => {
  const { server, port } = await recorder();
  const handle = shield.protect({ mode: "block", stream: sink() });
  try {
    assert.throws(
      () => http.get({ hostname: "api.partner.example", port, path: "/v?otp=482913", lookup: lookupToLocal }),
      shield.DataLeakBlocked,
    );
  } finally {
    handle.stop();
    server.close();
  }
});

test("localhost and allowHosts are quiet; stop() restores the originals", async () => {
  const { server, received, port } = await recorder();
  const original = { request: http.request, get: http.get, fetch: globalThis.fetch };
  const events = [];
  const handle = shield.protect({ mode: "block", allowHosts: ["partner.example"], onEvent: (e) => events.push(e), stream: sink() });
  try {
    assert.equal(await post(port, "password=hunter2secret"), 200);
    assert.equal(await post(port, "password=hunter2secret", "127.0.0.1"), 200);
  } finally {
    handle.stop();
    server.close();
  }
  assert.equal(events.length, 0);
  assert.equal(received.length, 2);
  assert.equal(http.request, original.request);
  assert.equal(http.get, original.get);
  assert.equal(globalThis.fetch, original.fetch);
  assert.equal(shield.isActive(), false);
});

test("fetch: block mode rejects before sending", async () => {
  const { server, received, port } = await recorder();
  const handle = shield.protect({ mode: "block", stream: sink() });
  try {
    // fetch has no lookup option: use an IP that is not on the local list but still reachable here
    await assert.rejects(
      fetch(`http://api.partner.example:${port}/x`, { method: "POST", body: JSON.stringify({ password: "S3cret!pass" }) }),
      shield.DataLeakBlocked,
    );
    await assert.rejects(
      fetch(`http://api.partner.example:${port}/x`, { method: "POST", body: new URLSearchParams({ otp: "482913" }) }),
      shield.DataLeakBlocked,
    );
  } finally {
    handle.stop();
    server.close();
  }
  assert.equal(received.length, 0);
});

test("checkDestinations asks the API about each new host once (origin only)", async () => {
  const checked = [];
  let lastBody = {};
  const api = http.createServer((req, res) => {
    let raw = "";
    req.on("data", (c) => (raw += c));
    req.on("end", () => {
      res.setHeader("Content-Type", "application/json");
      if (req.url === "/v1/devices") return res.end(JSON.stringify({ api_key: "rf_test" }));
      if (req.url.startsWith("/v1/links/quick")) {
        res.statusCode = 404; // an older server: Shield falls back to the full check
        return res.end(JSON.stringify({ error: "not found" }));
      }
      if (req.method === "POST") {
        lastBody = JSON.parse(raw);
        checked.push(lastBody.url);
        return res.end(JSON.stringify({ job_id: "job_1", status: "RUNNING" }));
      }
      const danger = String(lastBody.url).includes("evil");
      res.end(JSON.stringify({ status: "DONE", outcome: { verdict: danger ? "DANGER" : "NOTHING_BAD_FOUND" }, reply: "x" }));
    });
  });
  await new Promise((r) => api.listen(0, "127.0.0.1", r));
  const { server, port } = await recorder();
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "rf-shield-"));
  process.env.REDFLAGGED_HOME = home;
  const events = [];
  const handle = shield.protect({ mode: "block", checkDestinations: true, server: `http://127.0.0.1:${api.address().port}`, onEvent: (e) => events.push(e), stream: sink() });
  try {
    assert.equal(await post(port, "hello", "evil-login.example"), 200);
    await handle.waitForDestinationChecks();
    await assert.rejects(post(port, "hello", "evil-login.example"), shield.DataLeakBlocked);
    assert.equal(await post(port, "hello", "good.example"), 200);
    await handle.waitForDestinationChecks();
  } finally {
    handle.stop();
    server.close();
    api.close();
    delete process.env.REDFLAGGED_HOME;
  }
  assert.deepEqual(checked, ["http://evil-login.example/", "http://good.example/"]);
  assert.ok(events.some((e) => e.findings.some((f) => f.kind === "dangerous_destination")));
  const mode = fs.statSync(path.join(home, "shield.json")).mode & 0o777;
  assert.equal(mode, 0o600);
});

test("checkDestinations uses the quick address check when the server has it", async () => {
  const quick = [];
  let fullChecks = 0;
  const api = http.createServer((req, res) => {
    res.setHeader("Content-Type", "application/json");
    if (req.url === "/v1/devices") return res.end(JSON.stringify({ api_key: "rf_test" }));
    if (req.url.startsWith("/v1/links/quick")) {
      quick.push(req.url);
      const warn = req.url.includes("evil");
      return res.end(JSON.stringify({ verdict: warn ? "NOT_SURE" : "NOTHING_BAD_FOUND", warn }));
    }
    fullChecks += 1;
    res.statusCode = 500;
    res.end("{}");
  });
  await new Promise((r) => api.listen(0, "127.0.0.1", r));
  const { server, port } = await recorder();
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "rf-shield-"));
  process.env.REDFLAGGED_HOME = home;
  const handle = shield.protect({ mode: "block", checkDestinations: true, server: `http://127.0.0.1:${api.address().port}`, stream: sink() });
  try {
    assert.equal(await post(port, "hello", "evil-login.example"), 200);
    await handle.waitForDestinationChecks();
    await assert.rejects(post(port, "hello", "evil-login.example"), shield.DataLeakBlocked);
  } finally {
    handle.stop();
    server.close();
    api.close();
    delete process.env.REDFLAGGED_HOME;
  }
  assert.equal(fullChecks, 0);
  assert.deepEqual(quick, ["/v1/links/quick?url=http%3A%2F%2Fevil-login.example%2F"]);
});

test("register: zero-code mode from the command line", () => {
  const app = path.join(os.tmpdir(), `rf-shield-app-${process.pid}.js`);
  fs.writeFileSync(
    app,
    `const http = require("node:http");
     const s = http.createServer((q, r) => { q.resume(); q.on("end", () => r.end("ok")); }).listen(0, "127.0.0.1", () => {
       const req = http.request({ hostname: "api.partner.example", port: s.address().port, method: "POST",
         lookup: (h, o, cb) => (o && o.all ? cb(null, [{ address: "127.0.0.1", family: 4 }]) : cb(null, "127.0.0.1", 4)) },
         (res) => { res.resume(); res.on("end", () => { console.log("SENT"); s.close(); }); });
       req.on("error", (e) => { console.log("STOPPED", e.name); s.close(); });
       req.end("password=hunter2secret");
     });`,
  );
  const run = (mode) => {
    const env = { ...process.env, REDFLAGGED_SHIELD: mode };
    return execFileSync(process.execPath, ["-r", path.join(__dirname, "..", "register.js"), app], { env, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
  };
  try {
    assert.match(run("block"), /STOPPED DataLeakBlocked/);
    assert.match(run("warn"), /SENT/);
    assert.match(run("off"), /SENT/);
  } finally {
    fs.unlinkSync(app);
  }
});
