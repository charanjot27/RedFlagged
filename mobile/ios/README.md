# Red Flagged for iPhone

Three ways to check something before you trust it:

| Where | How |
|---|---|
| **🚩 keyboard** | Switch to the Red Flagged keyboard with 🌐. Copy a WhatsApp forward or link (or select text you typed), tap **🚩 Check copied**. The answer appears above the keys; tap it to expand. |
| **Share** | In WhatsApp, Messages, Photos or Files: Share → **Red Flagged**. Messages, links, photos, videos and app files (up to 20 MB). |
| **The app** | Paste a message or link and tap 🚩 Check. |

The answer always comes from the Red Flagged server. The phone never decides a verdict, and if a
check fails you see "Not sure", never a clean result.

**What iPhone does not allow:** no app can listen to phone calls, and a keyboard cannot read other
apps' messages (only what you copy, select or type). Call protection will come as "Add Red Flagged to
the call" (merge a Red Flagged number into the call).

## Install on your own iPhone for free

You need a Mac with **Xcode** (free, App Store) and your normal Apple ID.

```bash
brew install xcodegen
```
```bash
cd mobile/ios && xcodegen
```
```bash
open RedFlagged.xcodeproj
```

In Xcode:

1. Click the **RedFlagged** project → for each of the three targets (**RedFlagged**,
   **RedFlaggedKeyboard**, **RedFlaggedShare**) open **Signing & Capabilities** and choose your
   **Team** (add your Apple ID under Xcode → Settings → Accounts if it is not listed). If Xcode says
   the bundle id is taken, change `app.redflagged` to something unique, e.g. `com.yourname.redflagged`
   (keep `.keyboard` and `.share` on the extensions).
2. Plug in your iPhone, pick it at the top, press **Run** (▶).
3. On the iPhone: Settings → General → VPN & Device Management → trust your developer certificate.

With a free Apple ID the app stops opening after **7 days**: press Run again. A paid account
($99/year) removes that limit.

## Turn on the keyboard

Settings → General → Keyboard → Keyboards → **Add New Keyboard** → **Red Flagged**, then tap it and
turn on **Allow Full Access**. Full Access is needed only to send what you tap 🚩 on to the server;
the keyboard sends nothing else.

## Connect it to a server

* **Your Mac (testing):** run `redflagged serve --host 0.0.0.0 --port 8080`, find your Mac's Wi-Fi
  address (System Settings → Wi-Fi → Details), and in the app enter `http://<that address>:8080`.
  Plain `http://` works only in Debug builds and only for addresses on your own network.
* **AWS:** the `ApiUrl` output of your stack without `/v1` (https).

The keyboard and the share extension cannot read the app's settings unless the three share an
**App Group**, which free Apple IDs cannot use. So they use the address built into them: before
building, set `RF_DEFAULT_SERVER` in `project.yml` (or in Xcode's build settings) to the same address,
then run `xcodegen` again. With a paid account, uncomment the `entitlements` block in `project.yml`
for all three targets and they share settings automatically.

The first check signs the device up (`POST /v1/devices`) and keeps a device key. Nothing personal is
sent; the key only links the device to its own checks.

## Tests

`RedFlaggedCoreTests` cover the rules, the server's replies and the API client (with a stubbed
network). GitHub builds the app and runs them on every change (`.github/workflows/ios.yml`). In Xcode:
choose the **RedFlaggedCore** scheme and press ⌘U.

## Before the App Store

* Apple Developer Program ($99/year), App Store Connect listing, privacy policy link.
* Keyboards asking for Full Access are reviewed closely: explain in the listing and in the app exactly
  what is sent (only what the person taps 🚩 on) and that nothing typed is logged.
* Privacy manifests (`PrivacyInfo.xcprivacy`) are included for every target.
