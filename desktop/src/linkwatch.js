"use strict";
// "Watch copied links" (off by default): when a link is copied, offer to check it. Offer only:
// nothing is sent until the user clicks the notification.

const { clipboard, Notification } = require("electron");
const { isLinkOnly } = require("./lib/types");

class LinkWatcher {
  constructor(onAccept, intervalMs = 1500) {
    this.onAccept = onAccept;
    this.intervalMs = intervalMs;
    this.timer = null;
    this.last = "";
  }

  setEnabled(on) {
    if (on && !this.timer) {
      this.last = null; // the first read only records what is there
      this.timer = setInterval(() => this.tick().catch(() => {}), this.intervalMs);
    } else if (!on && this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }

  async tick() {
    const text = await clipboard.readText();
    const first = this.last === null;
    if (text === this.last) return;
    this.last = text;
    if (first) return;
    if (!isLinkOnly(text) || !Notification.isSupported()) return;
    const notice = new Notification({ title: "Red Flagged", body: "Check this link with Red Flagged?", silent: true });
    notice.on("click", () => this.onAccept(text));
    notice.show();
  }
}

module.exports = { LinkWatcher };
