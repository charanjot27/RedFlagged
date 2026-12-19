// Home page: send a message, link or file to the API, wait for the answer, show it.
// The verdict and its wording come from the server; this page never decides anything.
// Server text is inserted with textContent only.
(function () {
  "use strict";

  const cfg = window.REDFLAGGED || {};
  const api = cfg.apiBase || "";
  const $ = (id) => document.getElementById(id);
  const MAX_BYTES = 20 * 1024 * 1024;
  const LABELS = { DANGER: "warn", NOT_SURE: "watch", NOTHING_BAD_FOUND: "ok" };
  let mode = "text";

  const savedLanguage = localStorage.getItem("redflagged-language");
  if (savedLanguage) $("language").value = savedLanguage;
  $("language").addEventListener("change", () => localStorage.setItem("redflagged-language", $("language").value));

  function selectTab(next) {
    mode = next;
    for (const name of ["text", "file"]) {
      const on = name === next;
      $("tab-" + name).setAttribute("aria-selected", String(on));
      $("tab-" + name).classList.toggle("secondary", !on);
      $("panel-" + name).hidden = !on;
    }
  }
  $("tab-text").addEventListener("click", () => selectTab("text"));
  $("tab-file").addEventListener("click", () => selectTab("file"));

  // This browser's own key, made on first use (POST /v1/devices). Nothing personal is sent.
  async function deviceKey() {
    const saved = localStorage.getItem("redflagged-key");
    if (saved) return saved;
    const resp = await fetch(api + "/v1/devices", { method: "POST" });
    if (!resp.ok) throw new Error(resp.status === 429 ? "Too many sign-ups from this network. Try again later." : "Could not reach Red Flagged.");
    const key = (await resp.json()).api_key;
    localStorage.setItem("redflagged-key", key);
    return key;
  }

  async function call(path, options) {
    let key = await deviceKey();
    let resp = await fetch(api + path, { ...options, headers: { ...(options.headers || {}), "X-Api-Key": key } });
    if (resp.status === 401) { // key removed on the server: sign up again once
      localStorage.removeItem("redflagged-key");
      key = await deviceKey();
      resp = await fetch(api + path, { ...options, headers: { ...(options.headers || {}), "X-Api-Key": key } });
    }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(resp.status === 429 ? "Limit reached for now. Please try again later." : (data.error || "Something went wrong (" + resp.status + ")."));
    return data;
  }

  function typeForText(text) {
    return /^\s*(https?:\/\/|www\.)\S+\s*$/i.test(text) ? "link" : "text";
  }

  function typeForFile(file) {
    const name = file.name.toLowerCase();
    if (name.endsWith(".apk") || name.endsWith(".xapk") || file.type === "application/vnd.android.package-archive") return "app";
    if (file.type.startsWith("image/")) return "photo";
    if (file.type.startsWith("video/")) return "video";
    return "tool";
  }

  function base64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",", 2)[1] || "");
      reader.onerror = () => reject(new Error("Could not read the file."));
      reader.readAsDataURL(file);
    });
  }

  async function buildRequest() {
    const language = $("language").value;
    if (mode === "text") {
      const text = $("text").value.trim();
      if (!text) throw new Error("Paste a message or link first.");
      const type = typeForText(text);
      return type === "link" ? { type, url: text, language } : { type, text, language };
    }
    const file = $("file").files[0];
    if (!file) throw new Error("Choose a file first.");
    if (file.size > MAX_BYTES) throw new Error("This file is too big to check (limit 20 MB). Please don't open it yet.");
    const body = { type: typeForFile(file), filename: file.name, file_base64: await base64(file), language };
    if ($("caption").value.trim()) body.caption = $("caption").value.trim();
    return body;
  }

  async function waitForAnswer(jobId, language) {
    const deadline = Date.now() + 120000;
    let delay = 1000;
    while (Date.now() < deadline) {
      const data = await call("/v1/checks/" + encodeURIComponent(jobId) + "?language=" + encodeURIComponent(language), {});
      if (data.status === "DONE" && data.outcome) return data;
      await new Promise((r) => setTimeout(r, delay));
      delay = Math.min(delay + 500, 4000);
    }
    return null;
  }

  function show(data, jobId) {
    const verdict = (data && data.outcome && data.outcome.verdict) || "NOT_SURE";
    const banner = $("verdict");
    banner.className = "banner " + (LABELS[verdict] || "watch");
    const reply = (data && data.reply) || "⚠️ NOT SURE. We could not finish the check in time. Please don't trust it yet.";
    const lines = reply.split("\n");
    banner.textContent = lines[0];
    $("reply").textContent = lines.slice(1).join("\n").trim();

    const media = $("media");
    media.replaceChildren();
    const links = (data && data.media) || {};
    if (links.video) {
      const video = document.createElement("video");
      video.src = links.video;
      video.controls = true;
      const figure = document.createElement("figure");
      const caption = document.createElement("figcaption");
      caption.className = "muted";
      caption.textContent = "Recording from our throwaway phone: what the page did with fake details.";
      figure.append(video, caption);
      media.appendChild(figure);
    }
    $("evidence").href = (data && data.evidence_path) || "evidence.html?job=" + encodeURIComponent(jobId);
    sessionStorage.setItem("redflagged-key", localStorage.getItem("redflagged-key") || "");
    $("result").hidden = false;
    $("result").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  $("check").addEventListener("submit", async (e) => {
    e.preventDefault();
    const button = $("submit");
    button.disabled = true;
    $("result").hidden = true;
    $("status").textContent = "Checking… we are opening it so you don't have to.";
    try {
      const body = await buildRequest();
      const submitted = await call("/v1/checks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await waitForAnswer(submitted.job_id, body.language);
      $("status").textContent = "";
      show(data, submitted.job_id);
    } catch (err) {
      $("status").textContent = err.message;
    } finally {
      button.disabled = false;
    }
  });
})();
