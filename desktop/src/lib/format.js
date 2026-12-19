"use strict";
// Turning the server's answer into what the popup shows. The words come from the server.

const NOT_SURE = "⚠️ Not sure. We could not check this right now. Please don't trust it yet.";
const TOO_BIG = "⚠️ This file is too big to check (limit 20 MB). Please don't open it yet.";
const NOTHING_COPIED = "Copy a message or link first, then press the shortcut again.";
const CHECKING = "Checking… we are opening it so you don't have to.";

const VERDICT_CLASS = { DANGER: "danger", NOT_SURE: "unsure", NOTHING_BAD_FOUND: "clear" };

/** Popup view for a finished check. Unknown or missing verdicts are shown as "not sure". */
function resultView(result) {
  const verdict = result && VERDICT_CLASS[result.verdict] ? result.verdict : "NOT_SURE";
  const reply = result && typeof result.reply === "string" && result.reply.trim() ? result.reply.trim() : NOT_SURE;
  const [headline, ...rest] = reply.split("\n");
  return {
    state: "done",
    verdict,
    className: VERDICT_CLASS[verdict],
    headline,
    body: rest.join("\n").trim(),
    evidenceUrl: result && result.evidenceUrl ? result.evidenceUrl : null,
  };
}

function messageView(text, className = "unsure") {
  return { state: "done", verdict: "NOT_SURE", className, headline: text, body: "", evidenceUrl: null };
}

function errorView(error) {
  if (error && error.code === "TOO_BIG") return messageView(TOO_BIG);
  if (error && error.code === "NOTHING") return messageView(NOTHING_COPIED, "info");
  return messageView(NOT_SURE);
}

function checkingView() {
  return { state: "checking", verdict: null, className: "info", headline: CHECKING, body: "", evidenceUrl: null };
}

module.exports = { CHECKING, NOTHING_COPIED, NOT_SURE, TOO_BIG, checkingView, errorView, messageView, resultView };
