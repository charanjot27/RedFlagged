"""Amazon Textract reads the words in a screenshot (ImageText port).

Used on AWS, where Lambda has no Tesseract. Textract reads Latin-script text (English, Hinglish)
very well; it does not read Hindi or Punjabi script, so bootstrap chains it with Tesseract when
Tesseract is available (application/screenshot.FirstUsefulReader).
"""

from __future__ import annotations

from typing import Any

from redflagged.adapters.aws_errors import call
from redflagged.adapters.aws_images import fit_image

MAX_BYTES = 10 * 1024 * 1024  # DetectDocumentText limit for images sent as bytes
MAX_SIDE = 10_000


class TextractReader:
    def __init__(self, client: Any) -> None:
        self.client = client

    def read(self, image: bytes) -> str:
        document = {"Bytes": fit_image(image, MAX_BYTES, MAX_SIDE)}
        resp = call("textract", self.client.detect_document_text, Document=document)
        lines = [b.get("Text", "") for b in resp.get("Blocks", []) if b.get("BlockType") == "LINE"]
        return "\n".join(line for line in lines if line)
