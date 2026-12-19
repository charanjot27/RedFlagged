"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { fileRequest, isLinkOnly, MAX_FILE_BYTES, textRequest, typeForFile } = require("../src/lib/types");

test("a link on its own is checked as a link", () => {
  assert.deepEqual(textRequest("  https://sbi-kyc.example/login ", "hi"), {
    type: "link", url: "https://sbi-kyc.example/login", language: "hi",
  });
  assert.equal(textRequest("www.example.com", "en").url, "https://www.example.com");
});

test("a message with a link is checked as a message", () => {
  const body = textRequest("Your KYC is pending, update at https://x.example now", "en");
  assert.equal(body.type, "text");
  assert.equal(isLinkOnly("see https://x.example"), false);
});

test("empty text is refused and long text is cut", () => {
  assert.throws(() => textRequest("   ", "en"), RangeError);
  assert.equal(textRequest("a".repeat(9000), "en").text.length, 8000);
});

test("files get the right type", () => {
  assert.equal(typeForFile("wedding_card.pdf.apk"), "app");
  assert.equal(typeForFile("IMG-001.JPG"), "photo");
  assert.equal(typeForFile("clip.mp4"), "video");
  assert.equal(typeForFile("skill.zip"), "tool");
  assert.equal(typeForFile("noext"), "tool");
});

test("file requests carry only the name, never the folder", () => {
  const body = fileRequest("/Users/me/Downloads/card.apk", Buffer.from("PK"), "en");
  assert.equal(body.filename, "card.apk");
  assert.equal(body.type, "app");
  assert.equal(body.file_base64, "UEs=");
  assert.equal(fileRequest("C:\\x\\photo.png", Buffer.from("x"), "en").filename, "photo.png");
});

test("empty and too-big files are refused", () => {
  assert.throws(() => fileRequest("a.png", Buffer.alloc(0), "en"), RangeError);
  assert.throws(() => fileRequest("a.png", { length: MAX_FILE_BYTES + 1 }, "en"), /too big/);
});
