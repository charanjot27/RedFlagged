"use strict";
// Shows one answer. All text comes from the server and is inserted as plain text.
(function () {
  const $ = (id) => document.getElementById(id);
  const close = () => window.redflagged.closePopup();

  window.redflagged.onView((view) => {
    $("headline").className = "verdict " + (view.className || "info");
    $("headline").textContent = view.headline || "";
    $("body").textContent = view.body || "";
    $("evidence").hidden = !view.evidenceUrl;
    document.body.dataset.state = view.state;
    document.body.dataset.verdict = view.verdict || "";
  });

  $("close").addEventListener("click", close);
  $("done").addEventListener("click", close);
  $("evidence").addEventListener("click", () => window.redflagged.openEvidence());
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") close();
  });
})();
