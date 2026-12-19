"use strict";
// What counts as sensitive data. Same rules as the Python package (shared cases: sdk/test-vectors.json).
// Card numbers must pass Luhn, Aadhaar numbers Verhoeff, PAN numbers a valid holder-type letter,
// so ordinary numbers (timestamps, order ids) stay quiet. Only redacted previews are ever returned.

const MAX_SCAN_CHARS = 1_000_000;
const SEVERITY_ORDER = { low: 0, medium: 1, high: 2 };

const LABELS = {
  aws_access_key_id: "AWS access key",
  aws_secret_access_key: "AWS secret key",
  gcp_service_account: "Google Cloud service-account key",
  azure_storage_key: "Azure storage key",
  github_token: "GitHub token",
  gitlab_token: "GitLab token",
  slack_token: "Slack token",
  stripe_key: "Stripe key",
  openai_key: "OpenAI key",
  anthropic_key: "Anthropic key",
  private_key: "private key",
  jwt: "login token (JWT)",
  password_field: "password",
  otp_field: "OTP / PIN",
  cvv: "card CVV",
  card_number: "card number",
  aadhaar: "Aadhaar number",
  pan: "PAN number",
  indian_mobile: "mobile number",
  upi_id: "UPI id",
  ifsc: "IFSC code",
  email: "email address",
  dangerous_destination: "dangerous destination",
};

// A secret going to the service that issued it is normal (e.g. a GitHub token to api.github.com).
const AWS = ["amazonaws.com", "amazonaws.com.cn", "aws.amazon.com"];
const OWNERS = {
  aws_access_key_id: AWS,
  aws_secret_access_key: AWS,
  gcp_service_account: ["googleapis.com", "google.com"],
  azure_storage_key: ["core.windows.net", "azure.com", "azure.net"],
  github_token: ["github.com", "githubusercontent.com"],
  gitlab_token: ["gitlab.com"],
  slack_token: ["slack.com"],
  stripe_key: ["stripe.com"],
  openai_key: ["openai.com"],
  anthropic_key: ["anthropic.com"],
};

// Login tokens in these headers are how apps sign in; they are not leaks.
const AUTH_HEADERS = new Set(["authorization", "proxy-authorization", "cookie"]);

const STANDARD_HEADERS = new Set([
  "host", "user-agent", "accept", "accept-encoding", "accept-language", "content-type", "content-length",
  "connection", "transfer-encoding", "cache-control", "pragma", "origin", "referer", "te", "upgrade",
  "x-amz-date", "x-amz-content-sha256", "date", "if-none-match", "if-modified-since",
]);

const UPI_HANDLES =
  "okaxis|oksbi|okhdfcbank|okicici|ybl|ibl|axl|paytm|upi|apl|yapl|ptyes|ptsbi|pthdfc|ptaxis|" +
  "kotak|hdfcbank|icici|sbi|axisbank|airtel|freecharge|jio|naviaxis|yespay|abfspay|waicici|" +
  "wahdfcbank|waaxis|wasbi|timecosmos|idfcbank|indus|federal|rbl|pnb|boi|cnrb|barodampay|unionbank";

const PATTERNS = [
  ["aws_access_key_id", "high", /(?<![A-Z0-9])((?:AKIA|ASIA)[A-Z0-9]{16})(?![A-Z0-9])/g],
  [
    "aws_secret_access_key",
    "high",
    /(?:aws_?secret_?access_?key|secretaccesskey)["']?\s*[:=]\s*["']?([A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])/gi,
  ],
  ["gcp_service_account", "high", /"type"\s*:\s*"service_account"[\s\S]{0,2000}?"private_key(?:_id)?"\s*:\s*"([^"]+)"/g],
  ["azure_storage_key", "high", /AccountKey=([A-Za-z0-9+/]{80,90}={0,2})/gi],
  ["github_token", "high", /\b((?:gh[pousr]_[A-Za-z0-9]{36,255})|(?:github_pat_[A-Za-z0-9_]{22,255}))\b/g],
  ["gitlab_token", "high", /\b(glpat-[A-Za-z0-9_-]{20,})/g],
  ["slack_token", "high", /\b(xox[baprs]-[A-Za-z0-9-]{10,})/g],
  ["stripe_key", "high", /\b((?:sk|rk)_live_[A-Za-z0-9]{16,})/g],
  ["stripe_key", "medium", /\b((?:sk|rk)_test_[A-Za-z0-9]{16,})/g],
  ["anthropic_key", "high", /\b(sk-ant-[A-Za-z0-9_-]{20,})/g],
  ["openai_key", "high", /\b(sk-(?!ant-)(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{20,})/g],
  ["private_key", "high", /(-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----)/g],
  ["jwt", "medium", /\b(eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})/g],
  ["password_field", "medium", /(?:^|[&?\s"'{,])"?(?:password|passwd|pwd|passcode)"?\s*[:=]\s*"?([^&"\s,}]{1,200})/gi],
  ["cvv", "high", /(?:^|[&?\s"'{,])"?(?:cvv2?|cvc2?|card_?security_?code)"?\s*[:=]\s*"?(\d{3,4})(?!\d)/gi],
  ["otp_field", "medium", /(?:^|[&?\s"'{,])"?(?:otp|one_?time_?password|mpin|upi_?pin|pin)"?\s*[:=]\s*"?(\d{4,8})(?!\d)/gi],
  ["upi_id", "medium", new RegExp(`(?<![\\w.@-])([a-z0-9][a-z0-9._-]{1,255}@(?:${UPI_HANDLES}))(?![\\w.@-])`, "gi")],
  ["pan", "high", /(?<![A-Za-z0-9])([A-Z]{3}[ABCFGHLJPT][A-Z][0-9]{4}[A-Z])(?![A-Za-z0-9])/g],
  ["ifsc", "low", /(?<![A-Za-z0-9])([A-Z]{4}0[A-Z0-9]{6})(?![A-Za-z0-9])/g],
  ["email", "low", /(?<![\w.+-])([a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,})(?![\w-])/gi],
];

const AADHAAR = /(?<![\w-])([2-9]\d{3}[ -]?\d{4}[ -]?\d{4})(?![\w-])/g;
const CARD = /(?<![\w-])(\d(?:[ -]?\d){12,18})(?![\w-])/g;
const MOBILE = /(?<![\w+])((?:\+?91[ -]?)?[6-9]\d{4}[ -]?\d{5})(?!\w)/g;

const VERHOEFF_D = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
  [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
  [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
  [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
];
const VERHOEFF_P = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
  [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
  [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
];

function verhoeffValid(digits) {
  let check = 0;
  const reversed = [...digits].reverse();
  reversed.forEach((ch, i) => {
    check = VERHOEFF_D[check][VERHOEFF_P[i % 8][Number(ch)]];
  });
  return check === 0;
}

function luhnValid(digits) {
  let total = 0;
  [...digits].reverse().forEach((ch, i) => {
    let n = Number(ch);
    if (i % 2 === 1) {
      n *= 2;
      if (n > 9) n -= 9;
    }
    total += n;
  });
  return total % 10 === 0;
}

const CARD_BRANDS = /^(4|5[1-5]|2[2-7]|3[47]|6(?:011|5|4[4-9]|0|52)|35|30[0-5]|36|38)/;

/** First four and last two characters only, never the whole value. */
function redact(value) {
  const v = String(value).trim();
  return v.length < 10 ? "…" : `${v.slice(0, 4)}…${v.slice(-2)}`;
}

function finding(kind, severity, where, value, host = "") {
  return { kind, severity, where, preview: redact(value), host, label: LABELS[kind] || kind };
}

/** All sensitive values in `text` (at most 1 MB is read). */
function scanText(text, where = "text") {
  if (!text) return [];
  const input = String(text).slice(0, MAX_SCAN_CHARS);
  const found = [];
  const seen = new Set();
  const add = (kind, severity, value) => {
    const key = `${kind}\u0000${value}`;
    if (seen.has(key)) return;
    seen.add(key);
    found.push(finding(kind, severity, where, value));
  };
  for (const [kind, severity, pattern] of PATTERNS) {
    for (const m of input.matchAll(pattern)) add(kind, severity, m[1]);
  }
  for (const m of input.matchAll(AADHAAR)) {
    const digits = m[1].replace(/\D/g, "");
    if (digits.length === 12 && verhoeffValid(digits)) add("aadhaar", "high", digits);
  }
  for (const m of input.matchAll(CARD)) {
    const digits = m[1].replace(/\D/g, "");
    if (digits.length >= 13 && digits.length <= 19 && CARD_BRANDS.test(digits) && luhnValid(digits)) {
      add("card_number", "high", digits);
    }
  }
  for (const m of input.matchAll(MOBILE)) {
    let digits = m[1].replace(/\D/g, "");
    if (digits.length === 12 && digits.startsWith("91")) digits = digits.slice(2);
    if (digits.length === 10) add("indian_mobile", "medium", digits);
  }
  return found;
}

/** Form and query encodings undone, so "password=a%40b" is seen as it will be read. */
function decoded(text) {
  if (!text.includes("%") && !text.includes("+")) return text;
  try {
    return decodeURIComponent(text.replace(/\+/g, " "));
  } catch {
    return text.replace(/\+/g, " ");
  }
}

function hostMatches(host, suffixes) {
  const h = String(host || "").toLowerCase().replace(/\.$/, "");
  return suffixes.some((s) => {
    const suffix = String(s).toLowerCase().replace(/^\./, "");
    return h === suffix || h.endsWith(`.${suffix}`);
  });
}

function isLocal(host) {
  const h = String(host || "").toLowerCase().replace(/^\[|\]$/g, "");
  return h === "localhost" || h === "::1" || h === "0.0.0.0" || h.startsWith("127.") || h.endsWith(".localhost");
}

/** Findings for one outgoing request, minus what is normal for that destination. */
function scanRequest(host, url = "", headers = [], body = "") {
  const results = [];
  const q = url.indexOf("?");
  if (q >= 0) results.push(...scanText(decoded(url.slice(q + 1)), "url"));
  for (const [name, value] of headers) {
    const lname = String(name).toLowerCase();
    if (STANDARD_HEADERS.has(lname)) continue;
    for (const f of scanText(String(value), "header")) {
      if (AUTH_HEADERS.has(lname) && f.kind === "jwt") continue; // signing in with a session token is normal
      results.push(f);
    }
  }
  if (body) results.push(...scanText(decoded(String(body).slice(0, MAX_SCAN_CHARS)), "body"));
  return results
    .filter((f) => !(OWNERS[f.kind] && hostMatches(host, OWNERS[f.kind])))
    .map((f) => ({ ...f, host }));
}

function atLeast(findings, minimum) {
  const floor = SEVERITY_ORDER[minimum] ?? 1;
  return findings.filter((f) => (SEVERITY_ORDER[f.severity] ?? 0) >= floor);
}

module.exports = {
  LABELS,
  MAX_SCAN_CHARS,
  atLeast,
  hostMatches,
  isLocal,
  luhnValid,
  redact,
  scanRequest,
  scanText,
  verhoeffValid,
};
