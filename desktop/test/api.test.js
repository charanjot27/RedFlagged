"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const http = require("node:http");
const { Api, pollDelays } = require("../src/lib/api");

function fakeServer(handler) {
  const requests = [];
  const server = http.createServer((req, res) => {
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
      requests.push({ method: req.method, url: req.url, key: req.headers["x-api-key"], body });
      const [status, data] = handler(req, requests.length);
      res.writeHead(status, { "Content-Type": "application/json" });
      res.end(JSON.stringify(data));
    });
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve({ server, requests, url: `http://127.0.0.1:${server.address().port}` })));
}

function memoryKeys() {
  let key = null;
  return { get: () => key, set: (k) => (key = k) };
}

test("signs up once, sends the item, waits for the answer", async () => {
  let polls = 0;
  const { server, requests, url } = await fakeServer((req) => {
    if (req.url === "/v1/devices") return [201, { api_key: "rf_dev" }];
    if (req.url === "/v1/checks") return [202, { job_id: "job_1", status: "RUNNING" }];
    polls += 1;
    return polls < 2 ? [200, { status: "RUNNING" }] : [200, { status: "DONE", outcome: { verdict: "DANGER" }, reply: "🚩 DANGER." }];
  });
  try {
    const keys = memoryKeys();
    const api = new Api({ server: () => url, keys, sleep: async () => {} });
    const result = await api.check({ type: "text", text: "share OTP", language: "hi" });
    assert.deepEqual(result, { jobId: "job_1", verdict: "DANGER", reply: "🚩 DANGER.", evidenceUrl: `${url}/evidence.html?job=job_1` });
    assert.equal(keys.get(), "rf_dev");
    assert.equal(requests.filter((r) => r.url === "/v1/devices").length, 1);
    assert.equal(requests.find((r) => r.url === "/v1/checks").key, "rf_dev");
    assert.ok(requests.some((r) => r.url === "/v1/checks/job_1?language=hi"));
    await api.check({ type: "text", text: "again", language: "hi" });
    assert.equal(requests.filter((r) => r.url === "/v1/devices").length, 1); // key reused
  } finally {
    server.close();
  }
});

test("a removed key is forgotten, errors are raised, slow checks time out", async () => {
  const { server, url } = await fakeServer((req) => {
    if (req.url === "/v1/checks") return [401, { error: "invalid API key" }];
    return [500, {}];
  });
  try {
    const keys = memoryKeys();
    keys.set("rf_old");
    const api = new Api({ server: () => url, keys, sleep: async () => {} });
    await assert.rejects(api.check({ type: "text", text: "x", language: "en" }), /invalid API key/);
    assert.equal(keys.get(), null);
  } finally {
    server.close();
  }
  const slow = await fakeServer((req) =>
    req.url === "/v1/checks" ? [202, { job_id: "job_2" }] : [200, { status: "RUNNING" }],
  );
  try {
    const keys = memoryKeys();
    keys.set("rf_k");
    const api = new Api({ server: () => slow.url, keys, sleep: async () => {} });
    await assert.rejects(api.check({ type: "text", text: "x", language: "en" }, { totalMs: 3000 }), /did not finish/);
  } finally {
    slow.server.close();
  }
});

test("a strange job id from the server is refused", async () => {
  const { server, url } = await fakeServer(() => [202, { job_id: "../../etc" }]);
  try {
    const keys = memoryKeys();
    keys.set("rf_k");
    await assert.rejects(new Api({ server: () => url, keys }).check({ type: "text", text: "x" }), /bad job id/);
  } finally {
    server.close();
  }
});

test("polling stays within the time limit", () => {
  const delays = pollDelays(120000);
  assert.ok(delays.reduce((a, b) => a + b, 0) <= 120000);
  assert.equal(delays[0], 1000);
  assert.ok(delays.every((d) => d <= 4000));
});

test("evidence link: uses the server's read-only link, never an unexpected path", () => {
  const { evidenceUrl } = require("../src/lib/api");
  assert.equal(
    evidenceUrl("http://s", "job_1", "evidence.html?job=job_1&view=1999999999.abcdef"),
    "http://s/evidence.html?job=job_1&view=1999999999.abcdef",
  );
  assert.equal(evidenceUrl("http://s", "job_1", "https://evil.example/x"), "http://s/evidence.html?job=job_1");
  assert.equal(evidenceUrl("http://s", "job_1", undefined), "http://s/evidence.html?job=job_1");
});
