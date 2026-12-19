"""The web version in a real browser: one click from paste (or drop, or a screenshot) to an answer."""

import io
import os
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image

from redflagged.entrypoints.local_server import make_handler
from tests.helpers import make_app

sync_api = pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.sandbox

WEB = Path(__file__).resolve().parents[2] / "web"
SCAM = "URGENT: your SBI account will be blocked today. Share the OTP you received now."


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
    yield f"http://127.0.0.1:{server.server_address[1]}", app
    server.shutdown()


@pytest.fixture
def page(site):
    url, _app = site
    with sync_api.sync_playwright() as p:
        browser = _launch(p)
        tab = browser.new_page()
        tab.errors = []
        tab.on("pageerror", lambda e: tab.errors.append(str(e)))
        tab.on("console", lambda m: tab.errors.append(m.text) if m.type == "error" else None)
        tab.goto(url + "/")
        tab.select_option("#language", "en")
        yield tab
        browser.close()


def _answer(page):
    page.wait_for_selector("#result:not([hidden])", timeout=30000)
    return page.inner_text("#verdict")


def _png(color=(200, 30, 30)):
    out = io.BytesIO()
    Image.new("RGB", (40, 40), color).save(out, format="PNG")
    return out.getvalue()


def test_paste_text_one_click_gives_answer_and_what_to_do(page):
    page.fill("#text", SCAM)
    page.click("#submit")
    verdict = _answer(page)
    assert verdict.startswith(("⚠️", "🚩"))
    assert "OTP" in page.inner_text("#reasons")
    todo = page.inner_text("#todo")
    assert "OTP" in todo
    assert "safe" not in (verdict + page.inner_text("#reasons")).lower()
    page.click("#checked-box summary")
    assert "The words of the message" in page.inner_text("#checked")
    assert page.get_attribute("#evidence", "href").startswith("evidence.html?job=job_")
    page.click("#evidence")  # read-only evidence link opens without a key
    page.wait_for_selector("#result:not([hidden])", timeout=30000)
    assert page.inner_text("#verdict")
    assert page.errors == []


def test_choose_or_drop_a_file(page):
    page.set_input_files("#file", {"name": "card.png", "mimeType": "image/png", "buffer": _png()})
    assert "card.png" in page.inner_text("#file-name")
    page.click("#submit")
    assert _answer(page)
    assert page.errors == []


def test_paste_a_screenshot(page):
    data = list(_png((10, 120, 200)))
    page.evaluate(
        """(bytes) => {
            const file = new File([new Uint8Array(bytes)], "screenshot.png", {type: "image/png"});
            const data = new DataTransfer();
            data.items.add(file);
            document.dispatchEvent(new ClipboardEvent("paste", {clipboardData: data, bubbles: true}));
        }""",
        data,
    )
    assert "screenshot.png" in page.inner_text("#file-name")
    assert page.is_visible("#file-preview")
    page.click("#file-remove")
    assert page.is_hidden("#file-chip")


def test_language_switch_changes_the_page(page):
    page.select_option("#language", "hi")
    assert page.inner_text("#submit") == "🚩 जाँचें"
    assert "मैसेज" in page.get_attribute("#text", "placeholder")
    page.reload()  # remembered
    assert page.inner_text("#submit") == "🚩 जाँचें"
    page.select_option("#language", "en")


def test_empty_input_is_explained_not_sent(page):
    page.click("#submit")
    assert page.inner_text("#status") == "Paste a message or link, or choose a file first."
    assert page.is_hidden("#result")


def test_feedback_reaches_human_review(page):
    page.fill("#text", SCAM)
    page.click("#submit")
    _answer(page)
    page.click("#wrong")
    page.click("#wrong-choices button[data-expected='NOTHING_BAD_FOUND']")
    # Not wait_for_function: the page's CSP forbids eval, which it would need.
    page.wait_for_selector("#feedback-status:not(:empty)")
    assert "review" in page.inner_text("#feedback-status")
    assert page.errors == []


def test_status_get_and_api_pages(site):
    url, _app = site
    with sync_api.sync_playwright() as p:
        browser = _launch(p)
        tab = browser.new_page()
        errors = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.goto(url + "/status.html")
        tab.locator("#parts li").nth(5).wait_for()
        assert "working" in tab.inner_text("#overall").lower()
        tab.goto(url + "/get.html")
        assert tab.is_visible("#android") and tab.is_visible("#telegram")
        tab.goto(url + "/api.html")
        tab.locator(".endpoint").nth(9).wait_for()
        browser.close()
        assert errors == []
