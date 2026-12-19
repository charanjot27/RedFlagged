"""Pictures in the shape Amazon's image services accept (JPEG or PNG, under a size limit)."""

from __future__ import annotations

import io

from PIL import Image

from redflagged.adapters.image_tools import load_image

MAX_PIXELS = 60_000_000


def fit_image(data: bytes, max_bytes: int, max_side: int) -> bytes:
    """``data`` unchanged if it is already a small enough JPEG/PNG, else a resized JPEG."""
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt, size = probe.format, probe.size
    except OSError:
        fmt, size = None, (0, 0)
    if fmt in ("JPEG", "PNG") and len(data) <= max_bytes and max(size) <= max_side:
        return data
    picture = load_image(data, max_pixels=MAX_PIXELS)  # refuses decompression bombs
    picture.thumbnail((max_side, max_side))
    quality = 90
    while True:
        out = io.BytesIO()
        picture.save(out, format="JPEG", quality=quality)
        if out.tell() <= max_bytes or quality <= 40:
            return out.getvalue()
        quality -= 15
