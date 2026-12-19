import assert from "node:assert/strict";
import { test } from "node:test";

import {
  addRecent,
  checkBody,
  defaultLanguage,
  failureResult,
  normalizeServer,
  pollDelays,
  recentEntry,
  resultFromApi,
  siteKey,
  toBase64,
  typeFor,
  verdictClass,
} from "../src/logic.js";

test("text that is only a link is checked as a link", () => {
  assert.equal(typeFor("https://sbi-kyc-update.example/login"), "link");
  assert.equal(typeFor("  www.example.com  "), "link");
  assert.equal(typeFor("Update KYC now at https://x.example or account blocked"), "text");
  assert.equal(typeFor(""), "text");
});

test("request bodies match the API", () => {
  assert.deepEqual(checkBody("link", "www.example.com", "hi"), { type: "link", language: "hi", url: "https://www.example.com" });
  assert.deepEqual(checkBody("text", "hello", "xx"), { type: "text", language: "en", text: "hello" });
  assert.equal(checkBody("text", "a".repeat(9000), "en").text.length, 8000);
  assert.deepEqual(checkBody("photo", null, "pa", { filename: "a.jpg", file_base64: "AA==" }), {
    type: "photo", language: "pa", filename: "a.jpg", file_base64: "AA==",
  });
});

test("server addresses must be http or https", () => {
  assert.equal(normalizeServer(" https://api.example.com/ "), "https://api.example.com");
  assert.throws(() => normalizeServer("ftp://x"));
  assert.throws(() => normalizeServer("not a url"));
});

test("the server's answer is shown as given, never invented", () => {
  const data = { status: "DONE", outcome: { verdict: "DANGER" }, reply: "🚩 DANGER. Do not open this." };
  const r = resultFromApi(data, "https://s.example", "job_1", "en");
  assert.equal(r.cls, "danger");
  assert.equal(r.reply, "🚩 DANGER. Do not open this.");
  assert.equal(r.evidenceUrl, "https://s.example/evidence.html?job=job_1");
});

test("an unfinished or broken answer is Not sure, never a clean result", () => {
  for (const data of [null, { status: "RUNNING" }, { status: "DONE" }]) {
    const r = resultFromApi(data, "https://s", "job_1", "hi");
    assert.equal(r.verdict, "NOT_SURE");
    assert.match(r.reply, /^⚠️/);
  }
  const noReply = resultFromApi({ status: "DONE", outcome: { verdict: "NOTHING_BAD_FOUND" } }, "https://s", "j", "en");
  assert.match(noReply.reply, /Not sure/);
  assert.equal(failureResult("pa").cls, "unsure");
  assert.ok(!/safe/i.test(failureResult("en").reply.replace("Not sure", "")));
});

test("verdict colours", () => {
  assert.equal(verdictClass("DANGER"), "danger");
  assert.equal(verdictClass("NOTHING_BAD_FOUND"), "ok");
  assert.equal(verdictClass("NOT_SURE"), "unsure");
  assert.equal(verdictClass("anything else"), "unsure");
});

test("languages, sites, polling and recent answers", () => {
  assert.equal(defaultLanguage("hi-IN"), "hi");
  assert.equal(defaultLanguage("pa"), "pa");
  assert.equal(defaultLanguage("en-GB"), "en");
  assert.equal(siteKey("https://web.whatsapp.com/abc"), "web.whatsapp.com");
  assert.equal(siteKey("nonsense"), "");
  const delays = pollDelays(120000);
  assert.ok(delays.reduce((a, b) => a + b, 0) <= 120000);
  assert.ok(delays.every((d) => d >= 1000 && d <= 4000));
  const entry = recentEntry({ verdict: "DANGER", cls: "danger", reply: "🚩 DANGER.\nreasons", jobId: "j" }, "link", 5);
  assert.deepEqual(entry, { when: 5, kind: "link", verdict: "DANGER", cls: "danger", headline: "🚩 DANGER.", jobId: "j" });
  const list = Array.from({ length: 12 }, (_, i) => addRecent([], { n: i })[0]).reduce((l, e) => addRecent(l, e), []);
  assert.equal(list.length, 10);
});

test("base64 handles large files without a stack overflow", () => {
  const bytes = new Uint8Array(200000).map((_, i) => i % 256);
  assert.equal(toBase64(bytes), Buffer.from(bytes).toString("base64"));
});

test("evidence link: uses the server's read-only link, never an unexpected path", async () => {
  const { evidenceUrl } = await import("../src/logic.js");
  assert.equal(
    evidenceUrl("http://s", "job_1", "evidence.html?job=job_1&view=1999999999.abcdef"),
    "http://s/evidence.html?job=job_1&view=1999999999.abcdef",
  );
  assert.equal(evidenceUrl("http://s", "job_1", "javascript:alert(1)"), "http://s/evidence.html?job=job_1");
});
