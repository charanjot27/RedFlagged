// Content script: the floating 🚩 next to selected text and links, and the result card.
// It never sends anything by itself: only when the user clicks 🚩. Network calls happen in the
// background worker. All server text is inserted with textContent.
(() => {
  "use strict";
  if (window.top !== window || window.__redflaggedLoaded) return;
  window.__redflaggedLoaded = true;

  const api = globalThis.browser ?? chrome;
  const t = (key) => api.i18n.getMessage(key) || key;
  const MIN_SELECTION = 3;
  const LINK_DELAY_MS = 700;
  const site = location.hostname;

  let enabled = true;
  api.storage.local.get(["floatingOff", "disabledSites"]).then(applySettings);
  api.storage.onChanged.addListener((changes, area) => {
    if (area !== "local" || (!changes.floatingOff && !changes.disabledSites)) return;
    api.storage.local.get(["floatingOff", "disabledSites"]).then(applySettings);
  });
  function applySettings(s) {
    enabled = !s.floatingOff && !(s.disabledSites || []).includes(site);
    if (!enabled) hideButton();
  }

  // -- our own UI lives in a shadow root, so the site's styles cannot break it --------------

  const host = document.createElement("redflagged-ui");
  host.style.cssText = "all: initial; position: fixed; top: 0; left: 0; width: 0; height: 0; z-index: 2147483647;";
  const root = host.attachShadow({ mode: "open" });
  // A constructed stylesheet is not blocked by the site's Content-Security-Policy.
  fetch(api.runtime.getURL("src/card.css"))
    .then((r) => r.text())
    .then((css) => {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(css);
      root.adoptedStyleSheets = [sheet];
    })
    .catch(() => {});

  const button = document.createElement("button");
  button.className = "flag";
  button.type = "button";
  button.textContent = "🚩";
  button.title = t("buttonCheck");
  button.setAttribute("aria-label", t("buttonCheck"));
  button.hidden = true;
  root.appendChild(button);

  const card = document.createElement("section");
  card.className = "card";
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-live", "polite");
  card.setAttribute("aria-label", "Red Flagged");
  card.hidden = true;
  root.appendChild(card);

  function mount() {
    if (!host.isConnected) (document.body || document.documentElement).appendChild(host);
  }

  // -- floating 🚩 ---------------------------------------------------------------------------

  let pending = null; // {kind, value}
  let linkTimer = null;

  function showButtonAt(rect, request) {
    if (!enabled) return;
    mount();
    pending = request;
    const x = Math.min(Math.max(rect.right + 6, 4), window.innerWidth - 40);
    const y = Math.min(Math.max(rect.top - 34, 4), window.innerHeight - 40);
    button.style.left = x + "px";
    button.style.top = y + "px";
    button.hidden = false;
  }

  function hideButton() {
    button.hidden = true;
    pending = null;
  }

  function inOurUi(node) {
    return node === host || (node instanceof Node && host.contains(node));
  }

  function sensitive(node) {
    const el = node instanceof Element ? node : node && node.parentElement;
    if (!el) return false;
    const field = el.closest("input, textarea, [contenteditable]");
    if (!field) return false;
    const type = (field.getAttribute("type") || "").toLowerCase();
    const autocomplete = (field.getAttribute("autocomplete") || "").toLowerCase();
    return type === "password" || autocomplete.includes("password") || autocomplete.includes("one-time-code");
  }

  function onSelection(event) {
    if (event && inOurUi(event.target)) return;
    const selection = window.getSelection();
    const text = selection ? selection.toString().trim() : "";
    if (!selection || text.length < MIN_SELECTION || selection.rangeCount === 0) {
      if (pending && pending.source === "selection") hideButton();
      return;
    }
    if (sensitive(selection.anchorNode)) return;
    const rect = selection.getRangeAt(0).getBoundingClientRect();
    if (!rect.width && !rect.height) return;
    showButtonAt(rect, { kind: "auto", value: text, source: "selection" });
  }

  document.addEventListener("mouseup", (e) => setTimeout(() => onSelection(e), 0), true);
  document.addEventListener("keyup", (e) => {
    if (e.key === "Escape") {
      hideButton();
      hideCard();
      return;
    }
    if (e.shiftKey || e.key === "a") onSelection(e);
  }, true);

  document.addEventListener("mouseover", (e) => {
    if (!enabled || inOurUi(e.target)) return;
    const link = e.target instanceof Element ? e.target.closest("a[href]") : null;
    if (!link || !/^https?:/i.test(link.href)) return;
    clearTimeout(linkTimer);
    linkTimer = setTimeout(() => {
      if (window.getSelection().toString().trim()) return; // a selection wins
      showButtonAt(link.getBoundingClientRect(), { kind: "link", value: link.href, source: "link" });
    }, LINK_DELAY_MS);
  }, true);
  document.addEventListener("mouseout", (e) => {
    const link = e.target instanceof Element ? e.target.closest("a[href]") : null;
    if (link) clearTimeout(linkTimer);
  }, true);
  document.addEventListener("contextmenu", (e) => {
    const link = e.target instanceof Element ? e.target.closest("a[href]") : null;
    if (enabled && link && /^https?:/i.test(link.href)) {
      showButtonAt(link.getBoundingClientRect(), { kind: "link", value: link.href, source: "link" });
    }
  }, true);
  window.addEventListener("scroll", () => {
    if (pending && pending.source === "link") hideButton();
  }, { passive: true });

  button.addEventListener("mousedown", (e) => e.preventDefault()); // keep the selection
  button.addEventListener("click", () => {
    if (!pending) return;
    const request = pending;
    const rect = button.getBoundingClientRect();
    hideButton();
    renderChecking(rect);
    api.runtime.sendMessage({ type: "rf-check", kind: request.kind, value: request.value })
      .then((result) => renderResult(result))
      .catch(() => renderResult(null));
  });

  // -- the card ------------------------------------------------------------------------------

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function placeCard(rect) {
    mount();
    const width = Math.min(360, window.innerWidth - 16);
    const left = rect ? Math.min(Math.max(rect.left, 8), window.innerWidth - width - 8) : window.innerWidth - width - 16;
    const top = rect ? Math.min(rect.bottom + 8, window.innerHeight - 220) : 16;
    card.style.left = left + "px";
    card.style.top = Math.max(top, 8) + "px";
    card.style.width = width + "px";
  }

  function header() {
    const bar = el("div", "bar");
    bar.appendChild(el("strong", "brand", "🚩 Red Flagged"));
    const close = el("button", "close", "×");
    close.type = "button";
    close.setAttribute("aria-label", t("close"));
    close.addEventListener("click", hideCard);
    bar.appendChild(close);
    return bar;
  }

  function renderChecking(rect) {
    placeCard(rect);
    card.className = "card checking";
    card.replaceChildren(header(), el("p", "status", t("checking")));
    card.hidden = false;
  }

  function renderResult(result) {
    if (!result) result = { cls: "unsure", reply: t("failure"), evidenceUrl: null };
    if (card.hidden) placeCard(null);
    card.className = "card " + (result.cls || "unsure");
    const reply = String(result.reply || t("failure"));
    const [headline, ...rest] = reply.split("\n");
    const parts = [header(), el("p", "headline", headline)];
    const body = rest.join("\n").trim();
    if (body) parts.push(el("p", "reply", body));
    const actions = el("div", "actions");
    if (result.evidenceUrl) {
      const link = el("a", "evidence", t("seeEvidence"));
      link.href = result.evidenceUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      actions.appendChild(link);
    }
    const off = el("button", "off", t("turnOffSite"));
    off.type = "button";
    off.addEventListener("click", async () => {
      const s = await api.storage.local.get("disabledSites");
      const sites = new Set(s.disabledSites || []);
      sites.add(site);
      await api.storage.local.set({ disabledSites: [...sites] });
      hideCard();
    });
    actions.appendChild(off);
    parts.push(actions);
    card.replaceChildren(...parts);
    card.hidden = false;
    card.querySelector(".close").focus({ preventScroll: true });
  }

  function hideCard() {
    card.hidden = true;
  }

  // Results of context-menu checks arrive from the background worker.
  api.runtime.onMessage.addListener((message) => {
    if (!message || message.type !== "rf-show") return;
    if (message.state === "checking") renderChecking(null);
    else renderResult(message.result);
  });
})();
