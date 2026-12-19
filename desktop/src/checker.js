"use strict";
// One check: read the clipboard or a file, ask the server, show the answer in the popup.

const fs = require("node:fs");
const { clipboard } = require("electron");
const { fileRequest, MAX_FILE_BYTES, textRequest } = require("./lib/types");
const { checkingView, errorView, resultView } = require("./lib/format");

class NothingToCheck extends Error {
  constructor() {
    super("nothing to check");
    this.code = "NOTHING";
  }
}

class TooBig extends Error {
  constructor() {
    super("too big");
    this.code = "TOO_BIG";
  }
}

/** What is on the clipboard, as a request body. Text wins over an image. */
async function clipboardRequest(language) {
  const text = await clipboard.readText();
  if (typeof text === "string" && text.trim()) return textRequest(text, language);
  for (const item of await clipboard.read()) {
    const type = item.types.find((t) => t.startsWith("image/"));
    if (!type) continue;
    const blob = await item.getType(type);
    if (blob.size > MAX_FILE_BYTES) throw new TooBig();
    const bytes = Buffer.from(await blob.arrayBuffer());
    return fileRequest(`clipboard.${type.slice(6).replace(/[^a-z0-9]/g, "") || "png"}`, bytes, language);
  }
  throw new NothingToCheck();
}

function fileRequestFromDisk(filePath, language) {
  const size = fs.statSync(filePath).size;
  if (size > MAX_FILE_BYTES) throw new TooBig();
  return fileRequest(filePath, fs.readFileSync(filePath), language);
}

/** Problems with what the user gave us (empty, too big) get their own message. */
function asRequestError(error) {
  if (error instanceof TooBig || error instanceof NothingToCheck) return error;
  if (error instanceof RangeError) return error.message === "too big" ? new TooBig() : new NothingToCheck();
  return error;
}

class Checker {
  /**
   * @param {object} deps
   * @param {import("./lib/api").Api} deps.api
   * @param {() => object} deps.settings  current settings
   * @param {(view: object) => void} deps.show  shows a view in the popup
   * @param {() => void} deps.needConsent  opens the settings window to ask for consent
   * @param {import("./selection").SelectionReader} [deps.selection]  reads highlighted text
   */
  constructor({ api, settings, show, needConsent, selection }) {
    this.api = api;
    this.selection = selection || null;
    this.settings = settings;
    this.show = show;
    this.needConsent = needConsent;
    this.busy = false;
  }

  checkClipboard() {
    return this.run(() => clipboardRequest(this.settings().language));
  }

  /** The shortcut: highlighted text if there is some (and the setting is on), else what was copied. */
  checkSelectionOrClipboard() {
    return this.run(async () => {
      const { language, checkSelection } = this.settings();
      const text = checkSelection && this.selection ? await this.selection.read() : null;
      return text ? textRequest(text, language) : clipboardRequest(language);
    });
  }

  checkFile(filePath) {
    return this.run(() => fileRequestFromDisk(filePath, this.settings().language));
  }

  checkText(text) {
    return this.run(() => textRequest(text, this.settings().language));
  }

  /**
   * Runs one check. Returns the view shown last (used by tests).
   * @param {() => object | Promise<object>} makeRequest  builds the request body
   */
  async run(makeRequest) {
    if (!this.settings().consented) {
      this.needConsent();
      return null;
    }
    if (this.busy) return null;
    this.busy = true;
    try {
      let body;
      try {
        body = await makeRequest();
      } catch (error) {
        const view = errorView(asRequestError(error));
        this.show(view);
        return view;
      }
      this.show(checkingView());
      let view;
      try {
        view = resultView(await this.api.check(body));
      } catch (error) {
        console.warn("Red Flagged: check failed:", error && error.message); // no item content is logged
        view = errorView(error);
      }
      this.show(view);
      return view;
    } finally {
      this.busy = false;
    }
  }
}

module.exports = { Checker, NothingToCheck, TooBig, clipboardRequest };
