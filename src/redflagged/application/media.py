"""Ports for picture and video work used by the photo and deepfake checks.

The application layer only knows these interfaces. ``adapters/media.py`` implements them with
numpy, Pillow, OpenCV and ffmpeg. ``default_*`` load those adapters lazily so the checks can be
built without the composition root passing them in (tests, local runs).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol


class MediaError(ValueError):
    """The bytes are not a picture or video we are willing to open."""


class Regions(Protocol):
    @property
    def fraction(self) -> float: ...

    @property
    def boxes(self) -> Sequence[tuple[int, int, int, int]]: ...

    @property
    def diff_png(self) -> bytes: ...


class PictureTools(Protocol):
    def load(self, data: bytes) -> Any: ...
    def first_frame(self, video: bytes) -> bytes: ...
    def phash(self, picture: Any) -> str: ...
    def hamming(self, a: str, b: str) -> int: ...
    def similarity(self, a: Any, b: Any) -> float: ...
    def changed_regions(self, original: Any, suspect: Any) -> Regions: ...
    def to_jpeg(self, picture: Any) -> bytes: ...


class VideoTools(Protocol):
    def frames(self, video: bytes, count: int) -> list[bytes]: ...
    def audio(self, video: bytes) -> bytes | None: ...


def default_picture_tools() -> PictureTools:
    from redflagged.adapters.media import PillowPictureTools

    return PillowPictureTools()


def default_video_tools() -> VideoTools:
    from redflagged.adapters.media import FfmpegVideoTools

    return FfmpegVideoTools()
