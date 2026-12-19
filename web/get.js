// Fills the download buttons from config.js; hides the ones not published yet.
(function () {
  "use strict";
  const downloads = (window.REDFLAGGED && window.REDFLAGGED.downloads) || {};
  let missing = false;
  for (const link of document.querySelectorAll("[data-download]")) {
    const url = downloads[link.dataset.download];
    if (typeof url === "string" && /^https:\/\//.test(url)) {
      link.href = url;
      link.rel = "noopener";
    } else {
      link.hidden = true;
      missing = true;
    }
  }
  document.getElementById("not-yet").hidden = !missing;
})();
