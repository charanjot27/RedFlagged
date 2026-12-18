"""Photo fingerprints and comparison, with numpy and Pillow (OpenCV used when installed).

- ``phash``: DCT perceptual hash, robust to resizing and recompression.
- ``similarity``: direct comparison of two pictures, used to confirm a hash match.
- ``changed_regions``: lines up an original and a suspect copy and marks the parts that differ,
  ignoring the small changes that WhatsApp-style JPEG compression causes.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter

DEFAULT_MAX_PIXELS = 40_000_000
_COMPARE_SIZE = 256


class ImageError(ValueError):
    """The bytes are not a picture we are willing to open."""


def load_image(data: bytes, max_pixels: int = DEFAULT_MAX_PIXELS) -> Image.Image:
    """Open a picture safely: refuse decompression bombs before decoding the pixels."""
    try:
        with Image.open(io.BytesIO(data)) as probe:
            width, height = probe.size
            if width <= 0 or height <= 0 or width * height > max_pixels:
                raise ImageError(f"picture too large: {width}x{height}")
            probe.load()
            image = probe.convert("RGB")
    except ImageError:
        raise
    except (OSError, Image.DecompressionBombError, ValueError) as exc:
        raise ImageError(f"not a readable picture: {exc}") from exc
    return image


def _gray(image: Image.Image, size: int) -> np.ndarray:
    small = image.convert("L").resize((size, size), Image.Resampling.LANCZOS)
    return np.asarray(small, dtype=np.float64)


def _dct_matrix(n: int) -> np.ndarray:
    k = np.arange(n)[:, None]
    i = np.arange(n)[None, :]
    m: np.ndarray = np.cos(np.pi * (2 * i + 1) * k / (2 * n)) * np.sqrt(2 / n)
    m[0] /= np.sqrt(2)
    return m


_DCT32 = _dct_matrix(32)


def phash(image: Image.Image) -> str:
    """64-bit perceptual hash as 16 hex characters."""
    pixels = _gray(image, 32)
    dct = _DCT32 @ pixels @ _DCT32.T
    low = dct[:8, :8].flatten()
    median = np.median(low[1:])
    bits = low > median
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return f"{value:016x}"


def hamming(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()


def similarity(a: Image.Image, b: Image.Image) -> float:
    """Normalised correlation of the two pictures in grey, in [-1, 1]; 1 means the same picture."""
    x = _gray(a, _COMPARE_SIZE).flatten()
    y = _gray(b, _COMPARE_SIZE).flatten()
    x -= x.mean()
    y -= y.mean()
    denom = float(np.linalg.norm(x) * np.linalg.norm(y))
    if denom == 0:
        return 1.0 if np.allclose(x, y) else 0.0
    return float(np.dot(x, y) / denom)


@dataclass(frozen=True)
class ChangedRegions:
    fraction: float
    boxes: tuple[tuple[int, int, int, int], ...]  # (left, top, right, bottom) in suspect pixels
    diff_png: bytes


def _align(original: Image.Image, suspect: Image.Image) -> Image.Image:
    """Bring ``original`` into the suspect's frame. ORB + homography with OpenCV, else resize."""
    try:
        import cv2  # type: ignore[import-not-found]
    except ImportError:
        return original.resize(suspect.size, Image.Resampling.LANCZOS)
    a = cv2.cvtColor(np.asarray(original), cv2.COLOR_RGB2GRAY)
    b = cv2.cvtColor(np.asarray(suspect), cv2.COLOR_RGB2GRAY)
    orb = cv2.ORB_create(2000)
    ka, da = orb.detectAndCompute(a, None)
    kb, db = orb.detectAndCompute(b, None)
    if da is None or db is None or len(ka) < 10 or len(kb) < 10:
        return original.resize(suspect.size, Image.Resampling.LANCZOS)
    matches = sorted(cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(da, db), key=lambda m: m.distance)
    if len(matches) < 10:
        return original.resize(suspect.size, Image.Resampling.LANCZOS)
    src = np.array([ka[m.queryIdx].pt for m in matches[:200]], dtype=np.float32).reshape(-1, 1, 2)
    dst = np.array([kb[m.trainIdx].pt for m in matches[:200]], dtype=np.float32).reshape(-1, 1, 2)
    homography, _ = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    if homography is None:
        return original.resize(suspect.size, Image.Resampling.LANCZOS)
    warped = cv2.warpPerspective(np.asarray(original), homography, suspect.size)
    return Image.fromarray(warped)


def changed_regions(
    original: Image.Image,
    suspect: Image.Image,
    pixel_threshold: float = 40.0,
    cell: int = 16,
    min_cell_fraction: float = 0.25,
    work_width: int = 512,
) -> ChangedRegions:
    """Mark the parts of ``suspect`` that differ from ``original``.

    Both are blurred first so JPEG block noise does not count. A grid cell counts as changed when
    a quarter of its pixels differ strongly; single changed cells are dropped as noise.
    """
    scale = min(1.0, work_width / max(1, suspect.width))
    size = (max(cell, int(suspect.width * scale)), max(cell, int(suspect.height * scale)))
    sus = suspect.resize(size, Image.Resampling.LANCZOS)
    org = _align(original, suspect).resize(size, Image.Resampling.LANCZOS)

    blur = ImageFilter.GaussianBlur(radius=2)
    a = np.asarray(org.filter(blur).convert("L"), dtype=np.float64)
    b = np.asarray(sus.filter(blur).convert("L"), dtype=np.float64)
    a = a - a.mean() + b.mean()  # ignore overall brightness shifts
    changed = np.abs(a - b) > pixel_threshold

    rows, cols = size[1] // cell, size[0] // cell
    grid = np.zeros((rows, cols), dtype=bool)
    for r in range(rows):
        for c in range(cols):
            block = changed[r * cell : (r + 1) * cell, c * cell : (c + 1) * cell]
            grid[r, c] = block.mean() >= min_cell_fraction
    grid = _drop_isolated(grid)

    boxes = []
    inv = 1 / scale
    for row, col in zip(*np.nonzero(grid), strict=True):
        r, c = int(row), int(col)
        boxes.append(
            (int(c * cell * inv), int(r * cell * inv), int((c + 1) * cell * inv), int((r + 1) * cell * inv))
        )
    fraction = float(grid.mean()) if grid.size else 0.0
    return ChangedRegions(fraction=fraction, boxes=tuple(boxes), diff_png=_diff_picture(sus, grid, cell))


def _drop_isolated(grid: np.ndarray) -> np.ndarray:
    padded = np.pad(grid, 1)
    neighbours = sum(
        padded[1 + dr : 1 + dr + grid.shape[0], 1 + dc : 1 + dc + grid.shape[1]]
        for dr in (-1, 0, 1)
        for dc in (-1, 0, 1)
        if (dr, dc) != (0, 0)
    )
    return grid & (neighbours > 0)


def _diff_picture(suspect: Image.Image, grid: np.ndarray, cell: int) -> bytes:
    overlay = np.asarray(suspect.convert("RGB"), dtype=np.float64).copy()
    for r, c in zip(*np.nonzero(grid), strict=True):
        block = overlay[r * cell : (r + 1) * cell, c * cell : (c + 1) * cell]
        block[:] = block * 0.4 + np.array([255.0, 0.0, 0.0]) * 0.6
    out = io.BytesIO()
    Image.fromarray(overlay.astype(np.uint8)).save(out, format="PNG")
    return out.getvalue()


def to_jpeg(image: Image.Image, quality: int = 90) -> bytes:
    out = io.BytesIO()
    image.convert("RGB").save(out, format="JPEG", quality=quality)
    return out.getvalue()
