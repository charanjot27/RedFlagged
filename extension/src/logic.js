// Pure rules shared by the background worker and the popup (and tested with `node --test`).
// The verdict is never decided here: the server's rules decide; we only show its answer.

export const LANGUAGES = ["en", "hi", "pa", "hinglish"];
export const DEFAULT_SERVER = "http://127.0.0.1:8080";
export const MAX_FILE_BYTES = 20 * 1024 * 1024;
export const MAX_TEXT_CHARS = 8000;

const FAILURE = {
  en: "⚠️ Not sure. We could not check this right now. Please don't trust it yet.",
  hi: "⚠️ पक्का नहीं। हम अभी इसकी जाँच नहीं कर सके। अभी इस पर भरोसा न करें।",
  pa: "⚠️ ਪੱਕਾ ਨਹੀਂ। ਅਸੀਂ ਹਾਲੇ ਇਸਦੀ ਜਾਂਚ ਨਹੀਂ ਕਰ ਸਕੇ। ਹਾਲੇ ਭਰੋਸਾ ਨਾ ਕਰੋ।",
  hinglish: "⚠️ Pakka nahi. Hum abhi ise check nahi kar paaye. Abhi bharosa mat kijiye.",
};

const URL_ONLY = /^\s*(https?:\/\/|www\.)\S+\s*$/i;

export function language(code) {
  return LANGUAGES.includes(code) ? code : "en";
}

/** Browser UI language → our answer language (Hindi browsers get Hindi answers). */
export function defaultLanguage(uiLanguage) {
  const code = String(uiLanguage || "").toLowerCase();
  if (code.startsWith("hi")) return "hi";
  if (code.startsWith("pa")) return "pa";
  return "en";
}

/** Text that is only a link is checked as a link; anything else as a message. */
export function typeFor(text) {
  return URL_ONLY.test(String(text || "")) ? "link" : "text";
}

export function linkUrl(text) {
  const t = String(text).trim();
  return /^www\./i.test(t) ? "https://" + t : t;
}

/** A clean server address (http or https, no trailing slash), or an Error. */
export function normalizeServer(value) {
  const raw = String(value || "").trim().replace(/\/+$/, "");
  let url;
  try {
    url = new URL(raw);
  } catch {
    throw new Error("The server address must start with http:// or https://");
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error("The server address must start with http:// or https://");
  }
  return raw;
}

/** The request body for POST /v1/checks. */
export function checkBody(kind, value, lang, extra = {}) {
  const body = { type: kind, language: language(lang) };
  if (kind === "link") body.url = linkUrl(value);
  else if (kind === "text") body.text = String(value).slice(0, MAX_TEXT_CHARS);
  else Object.assign(body, extra);
  return body;
}

export function verdictClass(verdict) {
  if (verdict === "DANGER") return "danger";
  if (verdict === "NOTHING_BAD_FOUND") return "ok";
  return "unsure";
}

/** What a failed or unfinished check shows. Never a clean result. */
export function failureResult(lang) {
  return { ok: false, verdict: "NOT_SURE", cls: "unsure", reply: FAILURE[language(lang)], evidenceUrl: null, jobId: null };
}

/** Turns GET /v1/checks/{id} into what the card shows. */
export function resultFromApi(data, server, jobId, lang) {
  if (!data || data.status !== "DONE" || !data.outcome) return failureResult(lang);
  const verdict = String(data.outcome.verdict || "NOT_SURE");
  const reply = typeof data.reply === "string" && data.reply.trim() ? data.reply : FAILURE[language(lang)];
  return {
    ok: true,
    verdict,
    cls: verdictClass(verdict),
    reply,
    evidenceUrl: jobId ? evidenceUrl(server, jobId, data.evidence_path) : null,
    jobId,
  };
}

/** The server's read-only evidence link when it gives one (opens without the key), else the plain page. */
export function evidenceUrl(server, jobId, path) {
  const safe = typeof path === "string" && /^evidence\.html\?job=[A-Za-z0-9_-]+&view=[0-9]+\.[0-9a-f]+$/.test(path);
  return safe ? `${server}/${path}` : `${server}/evidence.html?job=${encodeURIComponent(jobId)}`;
}

/** Polling schedule: quick at first, then slower, within a time limit. */
export function pollDelays(totalMs = 120000) {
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

/** Base64 without blowing the call stack on large files. */
export function toBase64(bytes) {
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

export function siteKey(pageUrl) {
  try {
    return new URL(pageUrl).hostname;
  } catch {
    return "";
  }
}

/** A short entry for the popup's recent list. Keeps only our answer, never what was checked. */
export function recentEntry(result, kind, now = Date.now()) {
  const firstLine = String(result.reply || "").split("\n")[0].slice(0, 140);
  return { when: now, kind, verdict: result.verdict, cls: result.cls, headline: firstLine, jobId: result.jobId };
}

export function addRecent(list, entry, max = 10) {
  return [entry, ...(Array.isArray(list) ? list : [])].slice(0, max);
}
