"""The extension in real Chromium, against the real Red Flagged server."""

from __future__ import annotations

import re

import pytest

TIMEOUT = 60_000


def agree(context, extension_id):
    """First run opens the consent page; nothing is sent before 'I agree'."""
    consent = next((p for p in context.pages if "consent.html" in p.url), None)
    if consent is None:
        consent = context.wait_for_event("page", predicate=lambda p: "consent.html" in p.url, timeout=10_000)
    consent.wait_for_selector("#agree")
    consent.click("#agree")
    consent.wait_for_selector("#ready:not([hidden])")
    consent.close()


def use_server(worker, url):
    worker.evaluate("(url) => chrome.storage.local.set({ server: url })", url)


def select(page, element_id):
    page.evaluate(
        """(id) => {
            const node = document.getElementById(id);
            const range = document.createRange();
            range.selectNodeContents(node);
            const sel = window.getSelection();
            sel.removeAllRanges();
            sel.addRange(range);
            node.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
        }""",
        element_id,
    )


def card_text(page):
    """(headline, css class) of the result card, once the answer has arrived."""
    page.wait_for_selector("redflagged-ui .card:not(.checking):not([hidden]) .headline", timeout=TIMEOUT)
    headline = page.inner_text("redflagged-ui .card .headline")
    return headline, page.get_attribute("redflagged-ui .card", "class")


def test_consent_comes_first_and_nothing_is_sent_before(browser, server, pages):
    context, worker, extension_id = browser
    use_server(worker, server)
    result = worker.evaluate("() => redflagged.check('text', 'Share your OTP now')")
    assert result["needsConsent"] is True
    assert result["reply"].startswith("⚠️")
    agree(context, extension_id)
    assert worker.evaluate("() => chrome.storage.local.get('consent').then(s => s.consent)") is True


def test_selected_scam_text_gets_a_flag_and_the_servers_answer(browser, server, pages):
    context, worker, extension_id = browser
    agree(context, extension_id)
    use_server(worker, server)
    page = context.new_page()
    page.goto(pages + "/scam.html")
    select(page, "scam")
    page.wait_for_selector("redflagged-ui .flag:not([hidden])", timeout=5_000)
    page.click("redflagged-ui .flag")
    headline, _ = card_text(page)
    assert headline.startswith(("⚠️", "🚩"))
    assert "safe" not in headline.lower()
    evidence = page.get_attribute("redflagged-ui .card .evidence", "href")
    assert evidence.startswith(server + "/evidence.html?job=job_")


def test_link_gets_a_flag_on_hover(browser, server, pages):
    context, worker, extension_id = browser
    agree(context, extension_id)
    use_server(worker, server)
    page = context.new_page()
    page.goto(pages + "/scam.html")
    page.hover("#link")
    page.wait_for_selector("redflagged-ui .flag:not([hidden])", timeout=5_000)
    page.click("redflagged-ui .flag")
    headline, _ = card_text(page)
    assert headline.startswith("⚠️")  # look-alike SBI address; the page itself cannot be opened
    reasons = page.inner_text("redflagged-ui .card .reply")
    assert "sbi" in reasons.lower()


def test_no_flag_on_password_fields_or_disabled_sites(browser, server, pages):
    context, worker, extension_id = browser
    agree(context, extension_id)
    page = context.new_page()
    page.goto(pages + "/scam.html")
    page.evaluate(
        """() => { const f = document.getElementById('password'); f.focus(); f.select();
                   f.dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); }"""
    )
    page.wait_for_timeout(500)
    assert page.locator("redflagged-ui .flag:not([hidden])").count() == 0

    worker.evaluate("() => chrome.storage.local.set({ disabledSites: ['127.0.0.1'] })")
    page.wait_for_timeout(300)
    select(page, "scam")
    page.wait_for_timeout(500)
    assert page.locator("redflagged-ui .flag:not([hidden])").count() == 0


def test_context_menu_check_shows_the_card(browser, server, pages):
    context, worker, extension_id = browser
    agree(context, extension_id)
    use_server(worker, server)
    page = context.new_page()
    page.goto(pages + "/scam.html")
    tab_id = worker.evaluate(
        "(url) => chrome.tabs.query({}).then(tabs => tabs.find(t => t.url === url).id)", page.url
    )
    scam = "Your SBI KYC is pending. Share the OTP sent to your phone now."
    worker.evaluate("([id, text]) => redflagged.checkInTab(id, 'text', text)", [tab_id, scam])
    headline, _ = card_text(page)
    assert headline.startswith(("⚠️", "🚩"))


def test_popup_checks_pasted_text_and_lists_it(browser, server, pages):
    context, worker, extension_id = browser
    agree(context, extension_id)
    use_server(worker, server)
    popup = context.new_page()
    popup.goto(f"chrome-extension://{extension_id}/src/popup.html")
    popup.fill("#text", "See you at lunch tomorrow near the office.")
    popup.click("#check")
    popup.wait_for_selector("#result:not([hidden])", timeout=TIMEOUT)
    assert popup.inner_text("#headline").startswith("✅")
    popup.wait_for_function("() => document.querySelectorAll('#recent li').length >= 1")
    assert re.search(r"Nothing bad found", popup.inner_text("#recent"))


def test_server_down_means_not_sure(browser, server, pages):
    context, worker, extension_id = browser
    agree(context, extension_id)
    use_server(worker, "http://127.0.0.1:9")
    page = context.new_page()
    page.goto(pages + "/scam.html")
    select(page, "normal")
    page.click("redflagged-ui .flag")
    headline, cls = card_text(page)
    assert headline.startswith("⚠️ Not sure")
    assert "unsure" in cls


@pytest.mark.parametrize("language", ["hi"])
def test_answers_come_in_the_chosen_language(browser, server, pages, language):
    context, worker, extension_id = browser
    agree(context, extension_id)
    use_server(worker, server)
    worker.evaluate("(l) => chrome.storage.local.set({ language: l })", language)
    result = worker.evaluate("() => redflagged.check('text', 'Abhi OTP batao warna account band ho jayega')")
    assert "पक्का नहीं" in result["reply"] or "ख़तरा" in result["reply"]
