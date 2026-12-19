# Red Flagged for Mac, Windows and Linux

A small app that lives in your menu bar (Mac) or system tray (Windows, Linux).

1. Highlight (or copy) anything: a WhatsApp message, a link, an email; or copy a picture.
2. Press **⌘ Shift R** (Mac) or **Ctrl Shift R** (Windows, Linux).
3. A small window shows the answer from Red Flagged: 🚩 Danger, ⚠️ Not sure, or ✅ Nothing bad found,
   with the reasons. **See evidence** opens the full evidence page in your browser.

The tray menu also has **Check a file…** (photos, videos, .apk app files, .zip tools) and **Settings**.

**Highlighted text, no copying needed.** On Linux this just works. On Mac and Windows the app presses
Copy for you, reads the text, and puts your clipboard back exactly as it was. On a Mac, allow it once:
**System Settings → Privacy & Security → Accessibility → turn on Red Flagged** (macOS asks the first
time you press the shortcut). Until then, and whenever nothing is highlighted, the shortcut checks
what you copied. You can turn this off in Settings.

Optional, off by default: **Offer to check links I copy**. When you copy a link, a notification asks
"Check this link with Red Flagged?". Nothing is sent unless you click it.

## What it sends, and when

Nothing until you agree on the first screen. After that, only what you choose: the text you
highlighted, or what is on your clipboard, when you press the shortcut or click a menu item, or the file you pick. The computer signs up
once for a device key (no name, email or phone number), kept in the app's own folder and encrypted
by your system's keychain where available. The answer and its wording come from the server; the app
never decides a verdict itself.

## Install for testing (free)

Get the installer from GitHub: **Actions → desktop → the latest run → Artifacts**
(`RedFlagged-mac`, `RedFlagged-win`, `RedFlagged-linux`), or build it yourself (below).

* **Mac:** open `RedFlagged-mac-arm64.dmg` (Apple chip) or `RedFlagged-mac-x64.dmg` (Intel), drag
  Red Flagged to Applications, then open it. The first time macOS says it cannot check the developer:
  open **System Settings → Privacy & Security**, scroll down, click **Open Anyway**, and confirm.
  The 🚩 appears in the menu bar (there is no Dock icon). The app is ad-hoc signed (free, no Apple
  account), which avoids the "is damaged" error on Apple-chip Macs. If you still see it, run
  `xattr -cr "/Applications/Red Flagged.app"` and open it again.
* **Windows:** run `RedFlagged-win-x64.exe`. If Windows shows "Windows protected your PC", click
  **More info → Run anyway**. The 🚩 appears in the system tray (click ^ near the clock).
* **Linux:** `chmod +x RedFlagged-linux-x86_64.AppImage` and run it, or install the `.deb`.
  A tray needs a desktop with tray support (on GNOME, the AppIndicator extension).

In **Settings**, set the server address:

* your own computer: `http://127.0.0.1:8080` (run `redflagged serve` in the repository), or
* on AWS: the stack's `ApiUrl` output without `/v1`.

## Build from source

Needs Node.js 22.

```bash
cd desktop
npm ci
npm start              # run it
npm test               # unit tests
npm run e2e            # real app against a real server (Linux: xvfb-run -a npm run e2e)
npm run dist:mac       # or dist:win, dist:linux -> desktop/dist/
```

The end-to-end test starts the Python server itself (`pip install -e .` in the repository first).
`RF_E2E_EXECUTABLE=<packaged binary>` runs it against a built app instead of the source.

## Before giving it to other people

* **Mac:** an Apple Developer account ($99/year) to sign and notarize, so it opens without the
  warning. Set `mac.identity` and add notarization to the build.
* **Windows:** a code-signing certificate, so SmartScreen does not warn.
* Auto-update is not set up yet (no `publish` target).

## Security

Windows run with context isolation, sandboxing and no Node.js access. A small preload exposes only
the calls the two windows need. Pages are local files with a strict Content Security Policy.
Server text is shown as plain text. Links open in your browser only if they are on the server you
configured. Settings and the device key are private files (`0600`) in the app's own folder.
