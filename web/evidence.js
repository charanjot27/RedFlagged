// Evidence page: reads GET /v1/checks/{id} and shows the verdict, the reasons, every check's
// evidence, and any video or photos. Text from checks is inserted with textContent only.
(function () {
  "use strict";

  const cfg = window.REDFLAGGED || {};
  const $ = (id) => document.getElementById(id);
  const LABELS = {
    DANGER: ["warn", "🚩 DANGER"],
    NOT_SURE: ["watch", "⚠️ NOT SURE"],
    NOTHING_BAD_FOUND: ["ok", "✅ Nothing bad found"],
  };

  const params = new URLSearchParams(location.search);
  if (params.get("job")) $("job").value = params.get("job");
  const saved = sessionStorage.getItem("redflagged-key");
  if (saved) $("key").value = saved;

  $("lookup").addEventListener("submit", (e) => {
    e.preventDefault();
    load($("job").value.trim(), $("key").value.trim()).catch((err) => { $("status").textContent = err.message; });
  });
  // A read-only link from an app ("See evidence"): no key needed, the form is not shown.
  const view = params.get("view");
  if (params.get("job") && view) {
    $("lookup").hidden = true;
    loadWithView(params.get("job"), view).catch((err) => { $("status").textContent = err.message; });
  } else if ($("job").value && $("key").value) {
    $("lookup").requestSubmit();
  }

  async function loadWithView(job, token) {
    $("status").textContent = "Loading…";
    const url = (cfg.apiBase || "") + "/v1/checks/" + encodeURIComponent(job) + "?view=" + encodeURIComponent(token);
    const resp = await fetch(url);
    if (resp.status === 404) throw new Error("This evidence link has expired. Open the check again from the app.");
    if (!resp.ok) throw new Error("Could not load (" + resp.status + ").");
    const data = await resp.json();
    if (data.status !== "DONE" || !data.outcome) {
      $("status").textContent = "Still checking… this page will refresh.";
      setTimeout(() => loadWithView(job, token).catch(() => {}), 3000);
      return;
    }
    $("status").textContent = "";
    render(data);
  }

  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  async function load(job, key) {
    sessionStorage.setItem("redflagged-key", key);
    $("status").textContent = "Loading…";
    const resp = await fetch((cfg.apiBase || "") + "/v1/checks/" + encodeURIComponent(job), {
      headers: { "X-Api-Key": key },
    });
    if (resp.status === 404) throw new Error("No check with this id for this key.");
    if (!resp.ok) throw new Error("Could not load (" + resp.status + ").");
    const data = await resp.json();
    if (data.status !== "DONE" || !data.outcome) {
      $("status").textContent = "Still checking… this page will refresh.";
      setTimeout(() => load(job, key).catch(() => {}), 3000);
      return;
    }
    $("status").textContent = "";
    render(data);
  }

  function render(data) {
    const outcome = data.outcome;
    const [cls, label] = LABELS[outcome.verdict] || ["watch", outcome.verdict];
    const verdict = $("verdict");
    verdict.className = "banner " + cls;
    verdict.textContent = label;
    if (outcome.verdict === "DANGER") {
      verdict.appendChild(el("span", "If you have already lost money, call 1930 at once.", "advice"));
    }

    const reasons = $("reasons");
    reasons.textContent = "";
    for (const r of outcome.reasons || []) reasons.appendChild(el("li", r));
    if (!reasons.childElementCount) reasons.appendChild(el("li", "No warning signs were found."));

    const media = $("media");
    media.textContent = "";
    const links = data.media || {};
    const photos = el("div", undefined, "photos");
    for (const [name, url] of Object.entries(links)) {
      if (url.startsWith("file:")) {
        media.appendChild(el("p", name + ": saved on this computer at " + decodeURI(url.slice(7)), "muted"));
      } else if (name === "video") {
        media.appendChild(el("h2", "Recording from our throwaway phone"));
        const video = el("video");
        video.controls = true;
        video.src = url;
        media.appendChild(video);
      } else {
        const figure = el("figure");
        const img = el("img");
        img.src = url;
        img.alt = name;
        figure.appendChild(img);
        figure.appendChild(el("figcaption", name, "muted"));
        photos.appendChild(figure);
      }
    }
    if (photos.childElementCount) media.appendChild(photos);

    const checks = $("checks");
    checks.textContent = "";
    for (const c of data.evidence || []) {
      const card = el("div", undefined, "card");
      card.appendChild(el("strong", c.check + (c.completed ? "" : " (could not finish: Not sure)")));
      const list = el("ul");
      for (const e of c.evidence || []) {
        const item = el("li");
        item.appendChild(el("span", e.strength, "strength " + e.strength));
        item.appendChild(document.createTextNode(e.reason));
        list.appendChild(item);
      }
      if (!list.childElementCount) list.appendChild(el("li", c.completed ? "Nothing found." : "No result."));
      card.appendChild(list);
      checks.appendChild(card);
    }
    $("versions").textContent = "Rules " + outcome.rules_version + " · models " + outcome.model_version;
    $("result").hidden = false;
  }
})();
