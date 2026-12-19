"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { NOT_SURE, TOO_BIG, errorView, resultView } = require("../src/lib/format");

test("the server's reply is shown as headline and body", () => {
  const view = resultView({ verdict: "DANGER", reply: "🚩 DANGER. Do not open this.\n\nWhat we found:\n• asks for OTP", evidenceUrl: "http://s/e" });
  assert.equal(view.className, "danger");
  assert.equal(view.headline, "🚩 DANGER. Do not open this.");
  assert.equal(view.body, "What we found:\n• asks for OTP");
  assert.equal(view.evidenceUrl, "http://s/e");
});

test("missing or unknown answers are never shown as clean", () => {
  for (const result of [null, {}, { verdict: "SAFE", reply: "✅ all good" }, { verdict: "DANGER", reply: "" }]) {
    const view = resultView(result);
    assert.notEqual(view.className, "clear");
  }
  assert.equal(resultView({ verdict: "DANGER", reply: "" }).headline, NOT_SURE);
});

test("errors become Not sure, too-big files say so", () => {
  assert.equal(errorView(new Error("network")).headline, NOT_SURE);
  assert.equal(errorView({ code: "TOO_BIG" }).headline, TOO_BIG);
  assert.equal(errorView({ code: "NOTHING" }).className, "info");
});
