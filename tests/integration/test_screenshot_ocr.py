"""A real screenshot read with Tesseract, through the whole local pipeline."""

import io
import shutil

import pytest
from PIL import Image, ImageDraw, ImageFont

from redflagged.adapters.tesseract import TesseractReader
from redflagged.domain.fingerprint import file_fingerprint
from redflagged.domain.items import Item, ItemKind
from redflagged.domain.verdict import Verdict
from tests.helpers import make_app

pytestmark = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")


def screenshot(lines):
    font = ImageFont.load_default(size=30)
    image = Image.new("RGB", (900, 70 + 50 * len(lines)), "white")
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text((30, 30 + 50 * i), line, font=font, fill="black")
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


SCAM = [
    "Dear Customer, your SBI YONO account will be",
    "BLOCKED TODAY due to pending KYC update.",
    "Update now: https://sbi-kyc-update.example/login",
    "Share the OTP received on your mobile to verify.",
]
NORMAL = [
    "Hi beta, reached home safely.",
    "Dinner is at 8 tonight, please bring curd",
    "and vegetables on your way back from office.",
]


def test_tesseract_reads_the_link():
    text = TesseractReader().read(screenshot(SCAM))
    assert "sbi-kyc-update.example" in text
    assert "OTP" in text


def check(tmp_path, data):
    app = make_app(tmp_path)
    assert app.service.screenshot_reader is not None
    app.blobs.put("incoming/s.png", data)
    item = Item(kind=ItemKind.PHOTO, blob_key="incoming/s.png", filename="s.png")
    sub = app.service.submit(item, file_fingerprint(data), None)
    return app.service.result(sub.job_id)["outcome"]


def test_scam_screenshot_is_danger(tmp_path):
    outcome = check(tmp_path, screenshot(SCAM))
    assert outcome["verdict"] == Verdict.DANGER.value
    reasons = " ".join(outcome["reasons"])
    assert "OTP" in reasons and "sbi" in reasons.lower()


def test_ordinary_chat_screenshot_is_not_flagged(tmp_path):
    outcome = check(tmp_path, screenshot(NORMAL))
    assert outcome["verdict"] == Verdict.NOTHING_BAD_FOUND.value
