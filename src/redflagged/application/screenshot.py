"""Screenshots: read the words in a picture so the message and link checks can see them.

Scammers often send a screenshot instead of text. We read its words (OCR) before the checks start,
and put them on the item as its text, with the first link found as its URL. ``checks_for`` then
adds the message, news and link checks. A picture that is mostly words is treated as a screenshot:
the old-photo and edited-photo checks are skipped for it, because they judge photos, not text.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from redflagged.application.ports import BlobStore, ImageText
from redflagged.domain.items import SCREENSHOT_FLAG, Item, ItemKind, extract_urls

log = logging.getLogger(__name__)

MAX_CHARS = 8000
#: At least this many words read from a picture means it is a screenshot of text.
SCREENSHOT_MIN_WORDS = 12

_BLANK_LINES = re.compile(r"\n\s*\n+")
_SPACES = re.compile(r"[ \t]+")


def tidy(text: str) -> str:
    text = _SPACES.sub(" ", text.replace("\r", ""))
    return _BLANK_LINES.sub("\n\n", text).strip()[:MAX_CHARS]


@dataclass
class FirstUsefulReader:
    """Tries readers in order (e.g. Amazon Textract, then Tesseract) until one finds enough words.

    Textract reads Latin-script text very well but not Hindi or Punjabi script; Tesseract reads
    both. Any reader that fails is skipped; with no useful text the longest result is returned.
    """

    readers: Sequence[ImageText]
    min_words: int = 3

    def read(self, image: bytes) -> str:
        best = ""
        for reader in self.readers:
            try:
                text = reader.read(image)
            except Exception as exc:
                log.warning("a picture reader failed: %s", type(exc).__name__)
                continue
            if len(text.split()) >= self.min_words:
                return text
            if len(text) > len(best):
                best = text
        return best


def read_screenshot(item: Item, blobs: BlobStore, reader: ImageText) -> Item:
    """The item with the picture's words added. Any reading problem leaves the item unchanged."""
    if item.kind is not ItemKind.PHOTO or not item.blob_key:
        return item
    try:
        text = tidy(reader.read(blobs.get(item.blob_key)))
    except Exception:
        log.exception("could not read the words in a picture")
        return item
    if not text:
        return item
    urls = extract_urls(text)
    extra = dict(item.extra)
    if len(text.split()) >= SCREENSHOT_MIN_WORDS:
        extra[SCREENSHOT_FLAG] = "1"
    return replace(item, text=text, url=item.url or (urls[0] if urls else None), extra=extra)
