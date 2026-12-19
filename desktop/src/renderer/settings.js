"use strict";
(function () {
  const $ = (id) => document.getElementById(id);
  const FIELDS = { shortcut: "shortcut", language: "language", server: "server address" };

  function show(current) {
    $("consent").hidden = current.consented;
    $("form").hidden = !current.consented;
    $("shortcut").value = current.shortcut;
    $("language").value = current.language;
    $("server").value = current.server;
    $("watchLinks").checked = current.watchLinks;
    $("checkSelection").checked = current.checkSelection;
    $("selection-note").textContent =
      current.platform === "darwin"
        ? "Mac: allow Red Flagged in System Settings → Privacy & Security → Accessibility. Until then the shortcut checks what you copied."
        : "If nothing is highlighted, the shortcut checks what you copied.";
    $("openAtLogin").checked = current.openAtLogin;
    $("login-row").hidden = current.platform === "linux";
    $("shortcut-note").textContent = current.shortcutOk
      ? "Example: CommandOrControl+Shift+R"
      : "This shortcut could not be used (another app may use it). Try another, or use the tray menu.";
  }

  function status(text, isError) {
    $("status").textContent = text;
    $("status").className = isError ? "error" : "muted";
  }

  async function save(changes) {
    try {
      show(await window.redflagged.saveSettings(changes));
      status("Saved.");
    } catch (err) {
      const field = Object.keys(FIELDS).find((f) => String(err && err.message).includes(f));
      status(field ? `Please check the ${FIELDS[field]}.` : "Could not save.", true);
    }
  }

  $("agree").addEventListener("click", () => save({ consented: true }));
  $("form").addEventListener("submit", (e) => {
    e.preventDefault();
    save({
      shortcut: $("shortcut").value.trim(),
      language: $("language").value,
      server: $("server").value.trim(),
      watchLinks: $("watchLinks").checked,
      checkSelection: $("checkSelection").checked,
      openAtLogin: $("openAtLogin").checked,
    });
  });
  $("test").addEventListener("click", () => window.redflagged.checkCopied());

  window.redflagged.getSettings().then(show);
})();
