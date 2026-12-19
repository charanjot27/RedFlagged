// Shows GET /v1/health in plain words.
(function () {
  "use strict";
  const PARTS = {
    store: "Memory (remembers answers)",
    blobs: "File storage (photos, videos, app files)",
    sandbox: "Throwaway phone for opening links",
    factcheck: "Fact-checkers for news",
    ocr: "Reading words in screenshots",
    ai: "Simple-words explanations (AI)",
  };
  const WORDS = { ok: "Working", off: "Off", error: "Not working" };
  const $ = (id) => document.getElementById(id);

  async function load() {
    try {
      const data = await window.RF_API.health();
      const ok = data.status === "ok";
      $("overall").className = "verdict " + (ok ? "clear" : "danger");
      $("overall").textContent = ok
        ? "✅ Red Flagged is working."
        : "⚠️ Some parts are not working. Answers may say \"Not sure\" more often.";
      const list = $("parts");
      list.replaceChildren();
      for (const [key, label] of Object.entries(PARTS)) {
        const state = (data.checks && data.checks[key]) || "error";
        const item = document.createElement("li");
        const name = document.createElement("span");
        name.textContent = label;
        const value = document.createElement("span");
        value.className = state;
        value.textContent = WORDS[state] || state;
        item.append(name, value);
        list.appendChild(item);
      }
      $("version").textContent = `Version ${data.version}`;
    } catch {
      $("overall").className = "verdict danger";
      $("overall").textContent = "⚠️ We could not reach Red Flagged right now. Please try again soon.";
    }
  }
  load();
  setInterval(load, 30000);
})();
