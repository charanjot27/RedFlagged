// Toolbar popup: paste and check, language, server address, where 🚩 shows, recent answers.
import { DEFAULT_SERVER, defaultLanguage, language, normalizeServer, siteKey } from "./logic.js";
import { t, translatePage } from "./i18n.js";

const api = globalThis.browser ?? chrome;
const $ = (id) => document.getElementById(id);
translatePage();

const state = await api.storage.local.get(["consent", "server", "language", "floatingOff", "disabledSites", "recent"]);
$("consent-needed").hidden = state.consent === true;
$("server").value = state.server || DEFAULT_SERVER;
$("language").value = language(state.language || defaultLanguage(api.i18n.getUILanguage()));
$("floating").checked = !state.floatingOff;

// The site of the active tab (the popup itself has no page).
const [tab] = await api.tabs.query({ active: true, currentWindow: true }).catch(() => []);
const site = tab && /^https?:/i.test(tab.url || "") ? siteKey(tab.url) : "";
if (site) {
  $("site-label").textContent = `${t("popupThisSite")}: ${site}`;
  $("site").checked = !(state.disabledSites || []).includes(site);
} else {
  $("site-row").hidden = true;
}
renderRecent(state.recent || []);

$("language").addEventListener("change", () => api.storage.local.set({ language: $("language").value }));
$("floating").addEventListener("change", () => api.storage.local.set({ floatingOff: !$("floating").checked }));
$("site").addEventListener("change", async () => {
  const s = await api.storage.local.get("disabledSites");
  const sites = new Set(s.disabledSites || []);
  if ($("site").checked) sites.delete(site);
  else sites.add(site);
  await api.storage.local.set({ disabledSites: [...sites] });
});

$("save").addEventListener("click", async () => {
  try {
    const server = normalizeServer($("server").value);
    await api.storage.local.set({ server });
    $("server").value = server;
    $("server-status").textContent = t("popupSaved");
  } catch (err) {
    $("server-status").textContent = err.message;
  }
});

$("check").addEventListener("click", async () => {
  const text = $("text").value.trim();
  if (!text) {
    $("status").textContent = t("popupEmpty");
    return;
  }
  $("check").disabled = true;
  $("result").hidden = true;
  $("status").textContent = t("checking");
  try {
    const result = await api.runtime.sendMessage({ type: "rf-check", value: text });
    show(result);
  } finally {
    $("check").disabled = false;
  }
});

function show(result) {
  $("status").textContent = "";
  const reply = String((result && result.reply) || t("failure"));
  const [headline, ...rest] = reply.split("\n");
  $("result").className = "result " + ((result && result.cls) || "unsure");
  $("headline").textContent = headline;
  $("reply").textContent = rest.join("\n").trim();
  const evidence = $("evidence");
  evidence.hidden = !(result && result.evidenceUrl);
  if (result && result.evidenceUrl) evidence.href = result.evidenceUrl;
  $("result").hidden = false;
  api.storage.local.get("recent").then((s) => renderRecent(s.recent || []));
}

function renderRecent(list) {
  const ul = $("recent");
  ul.replaceChildren();
  if (!list.length) {
    const li = document.createElement("li");
    li.className = "muted";
    li.textContent = t("popupNoRecent");
    ul.appendChild(li);
    return;
  }
  for (const entry of list) {
    const li = document.createElement("li");
    li.className = (entry.cls || "unsure") + "-text";
    li.textContent = `${new Date(entry.when).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} · ${entry.headline}`;
    ul.appendChild(li);
  }
}
