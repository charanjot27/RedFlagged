"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { COPY_COMMANDS, SelectionReader } = require("../src/selection");

/** A fake system clipboard: holds items; readText reads the text item. */
function fakeClipboard(initial) {
  const board = {
    items: initial ? [initial] : [],
    async read() {
      return [...this.items];
    },
    async write(items) {
      this.items = [...items];
    },
    async readText() {
      const item = this.items.find((i) => i.text !== undefined);
      return item ? item.text : "";
    },
    async clear() {
      this.items = [];
    },
  };
  return board;
}

const noSleep = async () => {};

test("Mac/Windows: presses Copy, returns the highlighted text, restores what was copied before", async () => {
  for (const platform of ["darwin", "win32"]) {
    const clipboard = fakeClipboard({ text: "my earlier copy", kind: "user" });
    let pressed = 0;
    const reader = new SelectionReader({
      platform,
      clipboard,
      sleep: noSleep,
      pressCopy: async () => {
        pressed += 1;
        clipboard.items = [{ text: "  OTP batao abhi  " }];
      },
    });
    assert.equal(await reader.read(), "OTP batao abhi");
    assert.equal(pressed, 1);
    assert.deepEqual(clipboard.items, [{ text: "my earlier copy", kind: "user" }]); // put back exactly
  }
});

test("nothing highlighted: returns null and the clipboard is unchanged", async () => {
  const clipboard = fakeClipboard({ text: "kept" });
  const reader = new SelectionReader({ platform: "darwin", clipboard, sleep: noSleep, pressCopy: async () => {} });
  assert.equal(await reader.read(), null);
  assert.deepEqual(clipboard.items, [{ text: "kept" }]);
});

test("an empty clipboard stays empty after a check", async () => {
  const clipboard = fakeClipboard(null);
  const reader = new SelectionReader({
    platform: "win32",
    clipboard,
    sleep: noSleep,
    pressCopy: async () => {
      clipboard.items = [{ text: "selected" }];
    },
  });
  assert.equal(await reader.read(), "selected");
  assert.deepEqual(clipboard.items, []);
});

test("Mac without the Accessibility permission: never presses keys", async () => {
  const clipboard = fakeClipboard({ text: "kept" });
  let pressed = false;
  const reader = new SelectionReader({
    platform: "darwin",
    clipboard,
    sleep: noSleep,
    mayPressKeys: () => false,
    pressCopy: async () => {
      pressed = true;
    },
  });
  assert.equal(await reader.read(), null);
  assert.equal(pressed, false);
  assert.deepEqual(clipboard.items, [{ text: "kept" }]);
});

test("a failing Copy press gives null and still restores the clipboard", async () => {
  const clipboard = fakeClipboard({ text: "kept" });
  const reader = new SelectionReader({
    platform: "darwin",
    clipboard,
    sleep: noSleep,
    pressCopy: async () => {
      throw new Error("osascript not allowed");
    },
  });
  assert.equal(await reader.read(), null);
  assert.deepEqual(clipboard.items, [{ text: "kept" }]);
});

test("Linux reads the selection clipboard without pressing anything", async () => {
  const clipboard = fakeClipboard({ text: "copied" });
  clipboard.selection = fakeClipboard({ text: " highlighted " });
  const reader = new SelectionReader({
    platform: "linux",
    clipboard,
    sleep: noSleep,
    pressCopy: async () => assert.fail("must not press keys on Linux"),
  });
  assert.equal(await reader.read(), "highlighted");
});

test("copy commands are fixed programs with fixed arguments (no user text in them)", () => {
  assert.equal(COPY_COMMANDS.darwin[0], "osascript");
  assert.match(COPY_COMMANDS.darwin[1][1], /keystroke "c" using command down/);
  assert.equal(COPY_COMMANDS.win32[0], "powershell.exe");
  assert.match(COPY_COMMANDS.win32[1].at(-1), /SendWait\('\^c'\)/);
});
