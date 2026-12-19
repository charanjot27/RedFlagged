# Red Flagged browser extension

A 🚩 button wherever you read: WhatsApp Web, Gmail, any website. Works in **Chrome, Edge, Brave and
Firefox** on Mac, Windows and Linux, from one codebase.

| How | What happens |
|---|---|
| Select any text | A small 🚩 appears next to it. Click it to check the message. |
| Point at a link | After a moment a 🚩 appears next to the link. Click it to check the link. |
| Right-click | **Check with Red Flagged** on selected text, a link or a picture. |
| Toolbar button | Paste a message or link, choose the answer language, see recent answers. |

The answer appears in a small card on the page, in the colour of the verdict (red Danger, amber
Not sure, green Nothing bad found), with **See evidence** for the full report. The words come from the
Red Flagged server; the extension never decides anything itself. If the server cannot be reached,
the card says **"⚠️ Not sure. We could not check this right now."** — never a clean result.

## Try it (free, no store account)

1. Start a server: `redflagged serve` (see the main README), or use your AWS `ApiUrl`.
2. **Chrome / Edge / Brave:** open `chrome://extensions` (or `edge://extensions`), turn on
   **Developer mode**, click **Load unpacked**, and choose this `extension` folder.
3. **Firefox:** run `./scripts/package.sh`, open `about:debugging#/runtime/this-firefox`,
   **Load Temporary Add-on**, and choose `dist/redflagged-firefox.zip`. Firefox asks you to allow the
   extension on all sites the first time (needed for the 🚩 button).
4. Read and accept the first-run page. Nothing is sent before you agree.
5. Click the toolbar 🚩 and set **Server address** (default `http://127.0.0.1:8080`).

## Privacy

* Nothing is checked automatically. Only what you click 🚩 on, or choose in the right-click menu,
  is sent to the server you set.
* The extension does not read your pages for us: its page script only draws the 🚩 and the card.
  All network calls happen in the background worker.
* No 🚩 on password or one-time-code fields. Turn the 🚩 off everywhere, or per site, in the toolbar
  popup or from the card.
* The popup's recent list keeps only our answer's first line, never what you checked.

**Why it asks for all sites:** the 🚩 must appear next to text and links on any page you read, and a
picture you right-click is fetched from its own site. A narrower permission (`activeTab`) would only
work after clicking the toolbar button first on every page.

## Tests

```bash
cd extension && node --test tests/*.test.js          # logic
xvfb-run -a python -m pytest extension/tests -q      # from the repo root: real Chromium + real server
./scripts/package.sh                                 # dist/ zips for Chrome and Firefox
```

The browser tests load the extension into Chromium, start a real `redflagged serve`, and check: the
consent page comes first, selected scam text gets a 🚩 and the server's answer, links get a 🚩 on
hover, no 🚩 on password fields or turned-off sites, the right-click path, the popup, answers in
Hindi, and that a server that is down gives "Not sure". GitHub runs them on every change
(`.github/workflows/extension.yml`), checks the Firefox package with `web-ext lint`, and keeps the
zips as a download.

## Publishing

| Store | Cost | Notes |
|---|---|---|
| Chrome Web Store | $5 once | Upload `dist/redflagged-chrome.zip`. Explain the all-sites permission (above) and link your privacy policy. |
| Microsoft Edge Add-ons | Free | Same zip as Chrome. |
| Firefox Add-ons | Free | Upload `dist/redflagged-firefox.zip`. Its manifest declares the data it may send. |

Before publishing, set the default server in `src/logic.js` (`DEFAULT_SERVER`) to your https address.
