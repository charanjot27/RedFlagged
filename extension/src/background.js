// Background worker: the only part that talks to the Red Flagged server.
// Content scripts and the popup ask it to check something; nothing is checked automatically.
import {
  DEFAULT_SERVER,
  MAX_FILE_BYTES,
  addRecent,
  checkBody,
  defaultLanguage,
  failureResult,
  language,
  linkUrl,
  normalizeServer,
  pollDelays,
  recentEntry,
  resultFromApi,
  toBase64,
  typeFor,
} from "./logic.js";

const api = globalThis.browser ?? chrome;
const MENU_ID = "redflagged-check";

// -- settings ---------------------------------------------------------------------------------

async function settings() {
  const s = await api.storage.local.get(["consent", "server", "apiKey", "keyServer", "language", "recent"]);
  return {
    consent: s.consent === true,
    server: s.server || DEFAULT_SERVER,
    apiKey: s.keyServer === (s.server || DEFAULT_SERVER) ? s.apiKey : null,
    language: language(s.language || defaultLanguage(api.i18n.getUILanguage())),
    recent: s.recent || [],
  };
}

// -- server -----------------------------------------------------------------------------------

async function deviceKey(server, renew = false) {
  const s = await settings();
  if (s.apiKey && !renew) return s.apiKey;
  const resp = await fetch(server + "/v1/devices", { method: "POST" });
  if (!resp.ok) throw new Error("sign-up failed: " + resp.status);
  const key = (await resp.json()).api_key;
  await api.storage.local.set({ apiKey: key, keyServer: server });
  return key;
}

async function call(server, path, options = {}) {
  let key = await deviceKey(server);
  const send = (k) => fetch(server + path, { ...options, headers: { ...(options.headers || {}), "X-Api-Key": k } });
  let resp = await send(key);
  if (resp.status === 401) {
    key = await deviceKey(server, true); // the key was removed on the server: sign up again once
    resp = await send(key);
  }
  if (!resp.ok) throw new Error("server answered " + resp.status);
  return resp.json();
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * Checks one thing and returns what to show. Any problem gives "Not sure", never a clean result.
 * kind: "text" | "link" | "photo"; value: text, URL, or {bytes, filename} for photos.
 */
async function check(kind, value) {
  const s = await settings();
  if (!s.consent) {
    await openConsent();
    return { ...failureResult(s.language), needsConsent: true };
  }
  let result;
  try {
    const server = normalizeServer(s.server);
    const extra = kind === "photo" ? { filename: value.filename, file_base64: toBase64(value.bytes) } : {};
    const body = checkBody(kind, kind === "photo" ? null : value, s.language, extra);
    const submitted = await call(server, "/v1/checks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const jobId = submitted.job_id;
    const path = `/v1/checks/${encodeURIComponent(jobId)}?language=${encodeURIComponent(s.language)}`;
    let data = await call(server, path);
    for (const delay of pollDelays()) {
      if (data.status === "DONE") break;
      await sleep(delay);
      data = await call(server, path);
    }
    result = resultFromApi(data, server, jobId, s.language);
  } catch (err) {
    console.warn("Red Flagged check failed:", err && err.message);
    result = failureResult(s.language);
  }
  const fresh = await settings();
  await api.storage.local.set({ recent: addRecent(fresh.recent, recentEntry(result, kind)) });
  return result;
}

/** A shared photo: fetched here (not in the page), size-limited, sent as a file. */
async function fetchImage(srcUrl) {
  const resp = await fetch(srcUrl);
  if (!resp.ok) throw new Error("could not load the picture");
  const declared = Number(resp.headers.get("content-length") || 0);
  if (declared > MAX_FILE_BYTES) throw new Error("picture too big");
  const bytes = new Uint8Array(await resp.arrayBuffer());
  if (bytes.length > MAX_FILE_BYTES) throw new Error("picture too big");
  const name = (new URL(srcUrl).pathname.split("/").pop() || "picture").slice(0, 100);
  return { bytes, filename: name.includes(".") ? name : name + ".jpg" };
}

// -- showing results in the page -------------------------------------------------------------

async function show(tabId, message) {
  if (tabId == null || tabId < 0) return false;
  try {
    await api.tabs.sendMessage(tabId, message);
    return true;
  } catch {
    return false; // pages like the browser's own settings have no content script
  }
}

/** Used by the context menu (and by tests): check, showing progress and the answer in the tab. */
async function checkInTab(tabId, kind, value) {
  await show(tabId, { type: "rf-show", state: "checking" });
  let result;
  if (kind === "photo") {
    try {
      result = await check("photo", await fetchImage(value));
    } catch (err) {
      console.warn("Red Flagged picture failed:", err && err.message);
      result = failureResult((await settings()).language);
    }
  } else {
    result = await check(kind, value);
  }
  const shown = await show(tabId, { type: "rf-show", state: "result", result });
  if (!shown) {
    api.action.setBadgeText({ text: result.verdict === "DANGER" ? "!" : "✓" });
    api.action.setBadgeBackgroundColor({ color: result.verdict === "DANGER" ? "#b3261e" : "#8a5a00" });
  }
  return result;
}

async function openConsent() {
  await api.tabs.create({ url: api.runtime.getURL("src/consent.html") });
}

// -- wiring -----------------------------------------------------------------------------------

function createMenus() {
  api.contextMenus.removeAll(() => {
    api.contextMenus.create({
      id: MENU_ID,
      title: api.i18n.getMessage("menuCheck"),
      contexts: ["selection", "link", "image"],
    });
  });
}

api.runtime.onInstalled.addListener(async (details) => {
  createMenus();
  if (details.reason === "install") {
    const s = await settings();
    if (!s.consent) await openConsent();
  }
});
api.runtime.onStartup?.addListener(createMenus);

api.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== MENU_ID) return;
  const tabId = tab ? tab.id : -1;
  if (info.mediaType === "image" && info.srcUrl) checkInTab(tabId, "photo", info.srcUrl);
  else if (info.selectionText) checkInTab(tabId, typeFor(info.selectionText), info.selectionText);
  else if (info.linkUrl) checkInTab(tabId, "link", info.linkUrl);
});

api.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || message.type !== "rf-check") return false;
  const value = String(message.value || "").trim();
  if (!value) {
    settings().then((s) => sendResponse(failureResult(s.language)));
    return true;
  }
  const kind = message.kind === "link" ? "link" : typeFor(value);
  check(kind, kind === "link" ? linkUrl(value) : value).then(sendResponse);
  return true; // answer asynchronously
});

// For tests and the popup's debugging: run a check as if the context menu was used.
globalThis.redflagged = { check, checkInTab };
