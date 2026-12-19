// Fills elements marked data-i18n="key" (text) or data-i18n-placeholder="key" with translations.
const api = globalThis.browser ?? chrome;
export const t = (key) => api.i18n.getMessage(key) || key;
export function translatePage(doc = document) {
  doc.documentElement.lang = api.i18n.getUILanguage().split("-")[0];
  for (const el of doc.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  for (const el of doc.querySelectorAll("[data-i18n-placeholder]")) el.placeholder = t(el.dataset.i18nPlaceholder);
}
