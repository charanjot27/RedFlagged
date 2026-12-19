"""Reads the words in a picture with Tesseract OCR (free; English, Hindi and Punjabi).

Install: macOS `brew install tesseract tesseract-lang`, Ubuntu/Debian
`apt-get install tesseract-ocr tesseract-ocr-hin tesseract-ocr-pan`.
"""

from __future__ import annotations

import io
import shutil
import subprocess
from collections.abc import Sequence
from functools import cached_property

from PIL import Image, ImageOps

from redflagged.adapters.image_tools import load_image

WANTED_LANGUAGES = ("eng", "hin", "pan")
MAX_PIXELS = 40_000_000
MIN_WIDTH = 1000  # small screenshots read better when enlarged


class TesseractError(RuntimeError):
    pass


class TesseractReader:
    def __init__(self, languages: Sequence[str] = WANTED_LANGUAGES, timeout: float = 30) -> None:
        binary = shutil.which("tesseract")
        if binary is None:
            raise TesseractError("tesseract is not installed")
        self.binary = binary
        self.wanted = tuple(languages)
        self.timeout = timeout

    @cached_property
    def languages(self) -> str:
        """The wanted languages that are installed (English at least)."""
        out = subprocess.run(
            [self.binary, "--list-langs"], capture_output=True, text=True, timeout=self.timeout, check=False
        )
        installed = set(out.stdout.split()) | set(out.stderr.split())
        found = [lang for lang in self.wanted if lang in installed]
        return "+".join(found or ["eng"])

    def read(self, image: bytes) -> str:
        picture = ImageOps.grayscale(load_image(image, max_pixels=MAX_PIXELS))
        if picture.width < MIN_WIDTH:
            scale = MIN_WIDTH / picture.width
            picture = picture.resize((MIN_WIDTH, int(picture.height * scale)), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        picture.save(buffer, format="PNG")
        try:
            out = subprocess.run(
                [self.binary, "stdin", "stdout", "-l", self.languages, "--psm", "3"],
                input=buffer.getvalue(),
                capture_output=True,
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise TesseractError("reading the picture took too long") from exc
        if out.returncode != 0:
            raise TesseractError(out.stderr.decode(errors="replace")[-300:])
        return out.stdout.decode("utf-8", errors="replace")


def tesseract_reader() -> TesseractReader | None:
    """A reader if Tesseract is installed, else None (screenshots are then checked as photos)."""
    try:
        return TesseractReader()
    except TesseractError:
        return None
