# Red Flagged for Android

One app, four ways to check something before you trust it:

| Where | How |
|---|---|
| **Keyboard** | Switch to the Red Flagged keyboard. Copy a WhatsApp forward or link (or select text you typed), tap **🚩 Check copied**. The answer appears above the keys; tap it to read it in full. |
| **Share** | In WhatsApp or any app: Share → Red Flagged. Works for messages, links, photos, videos and app files (.apk). |
| **Copy menu** | Select any text → **Check with Red Flagged**. |
| **Unknown calls** | Make Red Flagged your *caller ID & spam app*. When a number that is not in your contacts rings, you get a warning. |

For unknown calls you choose, in the app:

* **Ask me with a quick tick** (default): a notification asks "Turn on Red Flagged for this call?" — tap **✓ Turn on**.
* **Always protect automatically**: every unknown caller is looked up at once.
* **Do nothing**.

The warning shows how many people reported the number, a "never share an OTP or PIN" reminder,
**Protection tips**, and **Report scam**. Red Flagged never blocks or silences a call.

## What phones do not allow (and what we do instead)

* **No app can listen to a phone call** on the same phone (Android blocks it). For live warnings, put
  the call on speaker and open the server's `call.html` page on a second phone or computer — the
  Protection tips screen gives the link. Same-phone listening needs a phone maker or telecom partner.
* **A keyboard cannot read other apps' messages.** It only sees what you copy, select or type in the
  box you are typing in, and sends nothing until you tap 🚩.
* Android only asks the caller-ID app about **numbers not in your contacts**.
* The verdict is never made on the phone: the server's rules decide; the app shows the answer.

## Build and install

Needs JDK 17+ and the Android SDK (Android Studio installs both).

```bash
cd mobile/android
./gradlew testDebugUnitTest lintDebug assembleDebug
```

The app file is `app/build/outputs/apk/debug/app-debug.apk`. Install it on a phone with USB debugging:

```bash
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

Or open `mobile/android` in Android Studio and press Run.

## Connect it to a server

The app talks to the Red Flagged API. In the app, scroll to **Server address**:

* **AWS:** the `ApiUrl` output of your stack (https), without `/v1`.
* **Your own computer (testing):** run `redflagged serve --host 0.0.0.0 --port 8080`, then enter
  `http://<your computer's Wi-Fi IP>:8080`. Plain `http://` works only in debug builds.

You can also bake the address into a build: `DEFAULT_SERVER` in `app/build.gradle.kts`.

The first check signs the phone up (`POST /v1/devices`) and stores a device key; nothing personal is sent.
Caller numbers are sent only for the lookup and are stored by the server as keyed hashes.

## Tests

```bash
./gradlew testDebugUnitTest
```

* `LogicTest`, `ApiJsonTest`: rules and parsing.
* `AndroidFlowsTest` (Robolectric): the real share screen, copy-menu check, keyboard 🚩 key and call
  warnings (both modes, and a failed lookup) against a fake server.
* `RealServerContractTest`: the app's client against a real server. Runs when `RF_SERVER` is set:

```bash
redflagged serve --port 8765 &
RF_SERVER=http://127.0.0.1:8765 ./gradlew testDebugUnitTest
```

GitHub runs all of these on every pull request (`.github/workflows/ci.yml`, job `android`).

## Before publishing on Google Play

* Sign the release build with your own upload key (never commit it).
* Fill in Play's **Data safety** form (device key, numbers looked up, items you choose to check) and
  link your privacy policy.
* Play reviews apps that ask for the caller-ID role and ship a keyboard: describe both features plainly
  in the listing.
* Test on real phones from several makers (Xiaomi, Samsung, Vivo, Oppo): some limit background work
  and notifications for new apps.
