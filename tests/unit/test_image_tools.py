import io

import pytest
from PIL import Image

from redflagged.adapters.image_tools import (
    ImageError,
    changed_regions,
    hamming,
    load_image,
    phash,
    similarity,
)
from tests.unit.photo_helpers import edited, jpeg, scene


def test_phash_survives_recompression_and_resize():
    original = scene(1)
    copy = load_image(jpeg(original, quality=35, scale=0.5))
    assert hamming(phash(original), phash(copy)) <= 6
    assert hamming(phash(original), phash(scene(2))) > 12


def test_similarity_confirms_same_picture():
    original = scene(1)
    assert similarity(original, load_image(jpeg(original, quality=40))) > 0.95
    assert similarity(original, scene(2)) < 0.7


def test_changed_regions_ignore_compression_but_find_edits():
    original = scene(3)
    recompressed = load_image(jpeg(original, quality=30, scale=0.6))
    assert changed_regions(original, recompressed).fraction < 0.01
    result = changed_regions(original, load_image(jpeg(edited(original), quality=60)))
    assert result.fraction > 0.02
    assert result.boxes
    assert Image.open(io.BytesIO(result.diff_png)).format == "PNG"


def test_load_image_refuses_bombs_and_junk():
    with pytest.raises(ImageError):
        load_image(jpeg(scene(1)), max_pixels=1000)
    with pytest.raises(ImageError):
        load_image(b"not a picture")
