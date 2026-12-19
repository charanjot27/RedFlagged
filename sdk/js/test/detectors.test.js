"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { luhnValid, redact, scanRequest, scanText, verhoeffValid } = require("../src/detectors");

// Fake secrets are stored split with [[]] so secret scanners don't flag the repository.
const vectors = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "test-vectors.json"), "utf8")).vectors.map((v) => ({
  ...v,
  text: v.text.split("[[]]").join(""),
}));

test("shared vectors (same answers as the Python package)", () => {
  for (const v of vectors) {
    const kinds = [...new Set(scanText(v.text).map((f) => f.kind))].sort();
    assert.deepEqual(kinds, [...v.kinds].sort(), v.text);
  }
});

test("checksums", () => {
  assert.ok(verhoeffValid("234123412346") && !verhoeffValid("234123412345"));
  assert.ok(luhnValid("4111111111111111") && !luhnValid("4111111111111112"));
});

test("previews never show the whole value", () => {
  for (const v of vectors) for (const f of scanText(v.text)) assert.ok(f.preview.length <= 7);
  assert.equal(redact("short"), "…");
});

test("a secret going to the service that issued it is normal", () => {
  const key = "AKIA" + "QX7RZ3TESTABCDEF";
  const sigv4 = [["Authorization", `AWS4-HMAC-SHA256 Credential=${key}/20261219/ap-south-1/s3/aws4_request`]];
  assert.deepEqual(scanRequest("s3.ap-south-1.amazonaws.com", "https://s3.ap-south-1.amazonaws.com/b", sigv4), []);
  assert.deepEqual(scanRequest("evil.example", "https://evil.example/", sigv4).map((f) => f.kind), ["aws_access_key_id"]);
});

test("ordinary data is quiet", () => {
  const body = JSON.stringify({ order_id: "ORD-2026-000123", ts: 1734567890123, amount: 49999, uuid: "550e8400-e29b-41d4-a716-446655440000", pinned: true });
  assert.deepEqual(scanRequest("api.example", "https://api.example/orders?page=2", [["X-Request-Id", "8d7f"]], body), []);
});

test("where is reported and encoding is undone", () => {
  const found = scanRequest("x.example", "https://x.example/p?otp=482913", [["X-Card", "4111111111111111"]], "password=a%40b123");
  assert.deepEqual(new Set(found.map((f) => `${f.kind}:${f.where}`)), new Set(["otp_field:url", "card_number:header", "password_field:body"]));
});
