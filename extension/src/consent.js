// First run: nothing is sent to the server until the user agrees here.
import { translatePage } from "./i18n.js";

const api = globalThis.browser ?? chrome;
translatePage();
const { consent } = await api.storage.local.get("consent");
if (consent === true) showReady();

document.getElementById("agree").addEventListener("click", async () => {
  await api.storage.local.set({ consent: true, consentAt: Date.now() });
  showReady();
});

function showReady() {
  document.getElementById("agree").hidden = true;
  document.getElementById("ready").hidden = false;
}
