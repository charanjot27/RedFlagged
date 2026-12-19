#!/usr/bin/env bash
# Builds dist/redflagged-chrome.zip (Chrome, Edge, Brave) and dist/redflagged-firefox.zip.
# Firefox needs background "scripts" instead of a service worker, and an add-on id.
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist build && mkdir -p dist build/chrome build/firefox

FILES=(manifest.json _locales icons src)
cp -R "${FILES[@]}" build/chrome/
cp -R "${FILES[@]}" build/firefox/

python3 - build/firefox/manifest.json <<'PY'
import json, sys
path = sys.argv[1]
manifest = json.load(open(path))
manifest["background"] = {"scripts": ["src/background.js"], "type": "module"}
manifest["browser_specific_settings"] = {
    "gecko": {
        "id": "redflagged@redflagged.app",
        "strict_min_version": "142.0",
        # Only what the user chooses to check is sent: a selected message, a link or a picture.
        "data_collection_permissions": {"required": ["websiteContent", "personalCommunications"]},
    }
}
json.dump(manifest, open(path, "w"), indent=2, ensure_ascii=False)
PY

(cd build/chrome && zip -qr ../../dist/redflagged-chrome.zip .)
(cd build/firefox && zip -qr ../../dist/redflagged-firefox.zip .)
rm -rf build
ls -l dist
