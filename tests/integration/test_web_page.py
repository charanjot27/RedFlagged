"""The web version in a real browser: paste a message, see the server's answer."""

import os
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from redflagged.entrypoints.local_server import make_handler
from tests.helpers import make_app

sync_api = pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.sandbox

WEB = Path(__file__).resolve().parents[2] / "web"


def _launch(p):
    path = os.environ.get("PLAYWRIGHT_CHROMIUM_PATH") or "/opt/pw-browsers/chromium"
    try:
        return p.chromium.launch(executable_path=path) if Path(path).exists() else p.chromium.launch()
    except sync_api.Error as exc:
        pytest.skip(f"Chromium is not available: {exc}")


@pytest.fixture
def site(tmp_path):
    app = make_app(tmp_path)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app, WEB))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_check_a_message_in_the_browser(site):
    with sync_api.sync_playwright() as p:
        browser = _launch(p)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        page.goto(site + "/")
        page.select_option("#language", "hi")
        page.fill("#text", "Aapka bank khata band ho jayega. Abhi OTP batao.")
        page.click("#submit")
        page.wait_for_selector("#result:not([hidden])", timeout=30000)

        banner = page.inner_text("#verdict")
        assert banner.startswith(("⚠️", "🚩"))
        assert "safe" not in (banner + page.inner_text("#reply")).lower()
        assert "OTP" in page.inner_text("#reply")
        assert page.get_attribute("#evidence", "href").startswith("evidence.html?job=job_")

        page.click("#evidence")  # the evidence page opens with the same browser key
        page.wait_for_selector("#result:not([hidden])", timeout=30000)
        assert page.inner_text("#verdict")
        browser.close()
        assert errors == []


def test_empty_input_is_explained_not_sent(site):
    with sync_api.sync_playwright() as p:
        browser = _launch(p)
        page = browser.new_page()
        page.goto(site + "/")
        page.click("#submit")
        assert page.inner_text("#status") == "Paste a message or link first."
        assert page.is_hidden("#result")
        browser.close()
