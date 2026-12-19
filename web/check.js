// Home page: paste, drop or choose something, press 🚩 Check, see the answer and what to do.
// The verdict and its wording come from the server; this page never decides anything.
// Everything from the server is inserted with textContent only.
(function () {
  "use strict";

  const { t, apply, current } = window.RF_I18N;
  const { call } = window.RF_API;
  const $ = (id) => document.getElementById(id);
  const MAX_BYTES = 20 * 1024 * 1024;
  const VERDICT_CLASS = { DANGER: "danger", NOT_SURE: "unsure", NOTHING_BAD_FOUND: "clear" };
  const STEPS = {
    text: ["step_reading", "step_signs", "step_decide"],
    link: ["step_link", "step_watch", "step_decide"],
    photo: ["step_words", "step_photo", "step_decide"],
    video: ["step_video", "step_photo", "step_decide"],
    app: ["step_app", "step_decide"],
    tool: ["step_app", "step_decide"],
  };

  let file = null;
  let lastJob = null;
  let lastHeadline = "";
  let stepTimer = null;
  let lang = apply(current());
  $("language").value = lang;

  $("language").addEventListener("change", () => {
    lang = apply($("language").value);
  });

  // ---- what to check -------------------------------------------------------------------

  function typeForText(text) {
    return /^\s*(https?:\/\/|www\.)\S+\s*$/i.test(text) ? "link" : "text";
  }

  function typeForFile(f) {
    const name = (f.name || "").toLowerCase();
    if (name.endsWith(".apk") || name.endsWith(".xapk") || f.type === "application/vnd.android.package-archive") return "app";
    if ((f.type || "").startsWith("image/")) return "photo";
    if ((f.type || "").startsWith("video/")) return "video";
    return "tool";
  }

  function setFile(f) {
    file = f || null;
    $("file-chip").hidden = !file;
    $("file-name").textContent = file ? `${file.name || "screenshot.png"} · ${Math.max(1, Math.round(file.size / 1024))} KB` : "";
    const preview = $("file-preview");
    if (preview.src) URL.revokeObjectURL(preview.src);
    if (file && (file.type || "").startsWith("image/")) {
      preview.src = URL.createObjectURL(file);
      preview.hidden = false;
    } else {
      preview.removeAttribute("src");
      preview.hidden = true;
    }
    $("status").textContent = "";
  }

  $("file").addEventListener("change", () => setFile($("file").files[0]));
  $("file-remove").addEventListener("click", () => {
    $("file").value = "";
    setFile(null);
  });

  const drop = $("drop");
  ["dragenter", "dragover"].forEach((name) =>
    drop.addEventListener(name, (e) => {
      e.preventDefault();
      drop.classList.add("dragging");
    }),
  );
  ["dragleave", "drop"].forEach((name) => drop.addEventListener(name, () => drop.classList.remove("dragging")));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) setFile(f);
    else if (e.dataTransfer) $("text").value = e.dataTransfer.getData("text") || $("text").value;
  });

  // Paste a screenshot anywhere on the page (Ctrl/⌘+V).
  document.addEventListener("paste", (e) => {
    const files = e.clipboardData ? Array.from(e.clipboardData.files || []) : [];
    const image = files.find((f) => (f.type || "").startsWith("image/"));
    if (image) {
      e.preventDefault();
      setFile(image);
    }
  });

  function base64(f) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",", 2)[1] || "");
      reader.onerror = () => reject(new Error(t("error", lang)));
      reader.readAsDataURL(f);
    });
  }

  async function buildRequest() {
    const text = $("text").value.trim();
    if (file) {
      if (file.size > MAX_BYTES) throw new Error(t("too_big", lang));
      const body = {
        type: typeForFile(file),
        filename: file.name || "screenshot.png",
        file_base64: await base64(file),
        language: lang,
      };
      if (text) body.caption = text.slice(0, 1000);
      return body;
    }
    if (!text) throw new Error(t("empty", lang));
    const type = typeForText(text);
    return type === "link" ? { type, url: text, language: lang } : { type, text, language: lang };
  }

  // ---- progress -------------------------------------------------------------------------

  function showSteps(type) {
    const list = $("steps");
    list.replaceChildren();
    for (const key of STEPS[type] || STEPS.text) {
      const li = document.createElement("li");
      li.dataset.key = key;
      li.textContent = t(key, lang);
      list.appendChild(li);
    }
    list.hidden = false;
    let index = 0;
    const advance = () => {
      const items = list.children;
      for (let i = 0; i < items.length; i++) {
        items[i].className = i < index ? "done" : i === index ? "active" : "";
      }
      if (index < items.length - 1) index += 1;
    };
    advance();
    clearInterval(stepTimer);
    stepTimer = setInterval(advance, type === "link" ? 6000 : 2500);
  }

  function stopSteps() {
    clearInterval(stepTimer);
    for (const li of $("steps").children) li.className = "done";
  }

  async function waitForAnswer(jobId) {
    const deadline = Date.now() + 150000;
    let delay = 1000;
    while (Date.now() < deadline) {
      const data = await call(`/v1/checks/${encodeURIComponent(jobId)}?language=${encodeURIComponent(lang)}`);
      if (data.status === "DONE" && data.outcome) return data;
      await new Promise((r) => setTimeout(r, delay));
      delay = Math.min(delay + 500, 4000);
    }
    return null;
  }

  // ---- the answer -----------------------------------------------------------------------

  function parseReply(reply) {
    const lines = String(reply || "").split("\n").map((l) => l.trim()).filter(Boolean);
    const headline = lines.shift() || "";
    const reasons = lines.filter((l) => l.startsWith("•")).map((l) => l.replace(/^•\s*/, ""));
    return { headline, reasons };
  }

  function li(text, cls) {
    const item = document.createElement("li");
    item.textContent = text;
    if (cls) item.className = cls;
    return item;
  }

  function checkedList(evidence) {
    const list = $("checked");
    list.replaceChildren();
    const rows = Array.isArray(evidence) ? evidence : [];
    for (const row of rows) {
      const found = Array.isArray(row.evidence) && row.evidence.length > 0;
      const state = !row.completed ? "c_failed" : found ? "c_found" : "c_ok";
      const item = document.createElement("li");
      item.className = state;
      const name = document.createElement("span");
      name.textContent = t("check_" + row.check, lang) || row.check;
      const result = document.createElement("span");
      result.className = "state";
      result.textContent = t(state, lang);
      item.append(name, result);
      list.appendChild(item);
    }
    if (!rows.length) list.appendChild(li(t("checked_none", lang)));
  }

  function show(data, jobId, failure) {
    const verdict = (data && data.outcome && data.outcome.verdict) || "NOT_SURE";
    const reply = failure || (data && data.reply) || t("slow", lang);
    const { headline, reasons } = parseReply(reply);
    lastJob = data ? jobId : null;
    lastHeadline = headline;

    const box = $("verdict");
    box.className = "verdict " + (VERDICT_CLASS[verdict] || "unsure");
    box.textContent = headline;

    $("reasons").replaceChildren(...reasons.map((r) => li(r)));
    $("reasons-box").hidden = reasons.length === 0;
    $("todo").replaceChildren(...t("todo_" + verdict, lang).map((r) => li(r)));

    const links = (data && data.media) || {};
    $("media").hidden = !links.video;
    if (links.video) $("video").src = links.video;
    else $("video").removeAttribute("src");

    checkedList(data && data.evidence);
    $("checked-box").hidden = !data;
    $("evidence").hidden = !data;
    $("evidence").href = (data && data.evidence_path) || "evidence.html";
    $("share").hidden = verdict === "NOTHING_BAD_FOUND";
    $("wrong").hidden = !data;
    $("wrong-choices").hidden = true;
    $("feedback-status").textContent = "";

    $("result").hidden = false;
    $("result").focus({ preventScroll: true });
    $("result").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  $("check").addEventListener("submit", async (e) => {
    e.preventDefault();
    const button = $("submit");
    $("result").hidden = true;
    $("status").textContent = "";
    let body;
    try {
      body = await buildRequest();
    } catch (err) {
      $("status").textContent = err.message;
      return;
    }
    button.disabled = true;
    button.textContent = t("checking", lang);
    showSteps(body.type);
    try {
      const submitted = await call("/v1/checks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await waitForAnswer(submitted.job_id);
      show(data, submitted.job_id, data ? null : t("slow", lang));
    } catch (err) {
      // A failed check must never look like a good result.
      show(null, null, `${t("error", lang)}\n• ${err.message}`);
    } finally {
      stopSteps();
      $("steps").hidden = true;
      button.disabled = false;
      button.textContent = t("check", lang);
    }
  });

  // ---- after the answer -----------------------------------------------------------------

  $("again").addEventListener("click", () => {
    $("result").hidden = true;
    $("text").value = "";
    $("file").value = "";
    setFile(null);
    $("text").focus();
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  $("share").addEventListener("click", async () => {
    // Only our headline and advice: never what the person checked.
    const text = `${lastHeadline} (${t("share_text", lang)})`;
    if (navigator.share) {
      try {
        await navigator.share({ title: "Red Flagged", text, url: location.origin + location.pathname });
        return;
      } catch {
        // cancelled: fall through to copying
      }
    }
    try {
      await navigator.clipboard.writeText(text);
      $("feedback-status").textContent = t("shared", lang);
    } catch {
      $("feedback-status").textContent = text;
    }
  });

  $("wrong").addEventListener("click", () => {
    $("wrong-choices").hidden = false;
  });

  for (const choice of $("wrong-choices").querySelectorAll("button")) {
    choice.addEventListener("click", async () => {
      if (!lastJob) return;
      try {
        await call(`/v1/checks/${encodeURIComponent(lastJob)}/feedback`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ expected_verdict: choice.dataset.expected, comment: "from the web page" }),
        });
        $("feedback-status").textContent = t("thanks", lang);
        $("wrong-choices").hidden = true;
      } catch (err) {
        $("feedback-status").textContent = err.message;
      }
    });
  }

  document.addEventListener("redflagged:language", (e) => {
    lang = e.detail;
    if (!$("submit").disabled) $("submit").textContent = t("check", lang);
  });
})();
