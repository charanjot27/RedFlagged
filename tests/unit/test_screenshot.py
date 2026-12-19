"""Screenshots: words read from a picture go to the message and link checks."""

from redflagged.adapters.local_blobs import LocalBlobStore
from redflagged.application.screenshot import read_screenshot, tidy
from redflagged.domain.items import SCREENSHOT_FLAG, CheckName, Item, ItemKind, checks_for, extract_urls

SCAM = (
    "Dear Customer, your SBI YONO account will be BLOCKED TODAY due to pending KYC.\n\n\n"
    "Update now: sbi-kyc-update.example/login\nEnter the OTP received on your mobile."
)


class Reader:
    def __init__(self, text="", error=None):
        self.text, self.error, self.calls = text, error, 0

    def read(self, image):
        self.calls += 1
        if self.error:
            raise self.error
        return self.text


def photo(tmp_path, **extra):
    blobs = LocalBlobStore(tmp_path)
    blobs.put("incoming/p.png", b"picture-bytes")
    return blobs, Item(kind=ItemKind.PHOTO, blob_key="incoming/p.png", **extra)


def test_screenshot_words_and_link_are_added(tmp_path):
    blobs, item = photo(tmp_path)
    read = read_screenshot(item, blobs, Reader(SCAM))
    assert "OTP" in read.text and "\n\n\n" not in read.text
    assert read.url == "https://sbi-kyc-update.example/login"
    assert read.extra[SCREENSHOT_FLAG] == "1"
    names = checks_for(read)
    assert CheckName.MESSAGE in names and CheckName.LINK_DOMAIN in names and CheckName.LINK in names
    assert CheckName.CHEAPFAKE not in names  # a picture of text is judged by its words


def test_photo_with_a_few_words_keeps_photo_checks(tmp_path):
    blobs, item = photo(tmp_path)
    read = read_screenshot(item, blobs, Reader("Delhi flood today"))
    assert SCREENSHOT_FLAG not in read.extra
    assert checks_for(read)[:2] == [CheckName.CHEAPFAKE, CheckName.MORPH]
    assert CheckName.MESSAGE in checks_for(read)


def test_no_words_or_reader_failure_leaves_a_plain_photo(tmp_path):
    blobs, item = photo(tmp_path)
    for reader in (Reader(""), Reader(error=RuntimeError("ocr broke"))):
        read = read_screenshot(item, blobs, reader)
        assert read == item
        assert checks_for(read) == [CheckName.CHEAPFAKE, CheckName.MORPH]


def test_only_photos_are_read(tmp_path):
    blobs, _ = photo(tmp_path)
    reader = Reader(SCAM)
    text_item = Item(kind=ItemKind.TEXT, text="hello")
    assert read_screenshot(text_item, blobs, reader) is text_item
    assert reader.calls == 0


def test_tidy_limits_and_collapses():
    assert tidy("a   b\r\n\n\n\nc") == "a b\n\nc"
    assert len(tidy("x" * 10_000)) == 8000


def test_links_without_https_are_found_but_not_ordinary_words():
    assert extract_urls("Update at sbi-kyc.xyz/login now") == ["https://sbi-kyc.xyz/login"]
    assert extract_urls("Go to sbi.co.in.") == ["https://sbi.co.in"]
    assert extract_urls("Open bit.ly/3abc") == ["https://bit.ly/3abc"]
    assert extract_urls("see https://a.example/x and paytm-kyc.in") == [
        "https://a.example/x",
        "https://paytm-kyc.in",
    ]
    for text in ("mail rahul@gmail.com", "e.g. Rs.500 by 5 p.m. i.e. today", "report.pdf photo.jpg"):
        assert extract_urls(text) == []
