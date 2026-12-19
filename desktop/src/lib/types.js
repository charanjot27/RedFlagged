"use strict";
// What kind of item the server should check. The verdict is never decided here.

const LINK_ONLY = /^\s*(https?:\/\/|www\.)\S+\s*$/i;

const EXTENSION_TYPES = {
  ".apk": "app",
  ".xapk": "app",
  ".jpg": "photo",
  ".jpeg": "photo",
  ".png": "photo",
  ".webp": "photo",
  ".gif": "photo",
  ".heic": "photo",
  ".mp4": "video",
  ".mov": "video",
  ".webm": "video",
  ".mkv": "video",
  ".3gp": "video",
};

const FILE_FILTERS = [
  { name: "Photos, videos, apps and tools", extensions: ["jpg", "jpeg", "png", "webp", "gif", "heic", "mp4", "mov", "webm", "mkv", "3gp", "apk", "xapk", "zip"] },
];

const MAX_TEXT_CHARS = 8000;
const MAX_FILE_BYTES = 20 * 1024 * 1024;

function isLinkOnly(text) {
  return LINK_ONLY.test(text || "");
}

/** The request body for copied text: a link on its own is checked as a link. */
function textRequest(text, language) {
  const trimmed = (text || "").trim();
  if (!trimmed) throw new RangeError("nothing to check");
  if (isLinkOnly(trimmed)) {
    const url = /^www\./i.test(trimmed) ? `https://${trimmed}` : trimmed;
    return { type: "link", url, language };
  }
  return { type: "text", text: trimmed.slice(0, MAX_TEXT_CHARS), language };
}

function typeForFile(fileName) {
  const name = String(fileName || "").toLowerCase();
  const dot = name.lastIndexOf(".");
  const ext = dot >= 0 ? name.slice(dot) : "";
  return EXTENSION_TYPES[ext] || "tool";
}

/** The request body for a file (bytes as a Buffer). */
function fileRequest(fileName, bytes, language) {
  if (!bytes || bytes.length === 0) throw new RangeError("the file is empty");
  if (bytes.length > MAX_FILE_BYTES) throw new RangeError("too big");
  return {
    type: typeForFile(fileName),
    filename: String(fileName).split(/[\\/]/).pop().slice(0, 200),
    file_base64: Buffer.from(bytes).toString("base64"),
    language,
  };
}

module.exports = { FILE_FILTERS, MAX_FILE_BYTES, MAX_TEXT_CHARS, fileRequest, isLinkOnly, textRequest, typeForFile };
