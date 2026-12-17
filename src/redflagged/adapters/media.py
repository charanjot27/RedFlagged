"""Implements the application's media ports with image_tools (numpy, Pillow) and video_tools (ffmpeg)."""

from __future__ import annotations

from PIL import Image

from redflagged.adapters import image_tools, video_tools
from redflagged.application.media import MediaError


class PillowPictureTools:
    def __init__(self, max_pixels: int = image_tools.DEFAULT_MAX_PIXELS) -> None:
        self.max_pixels = max_pixels

    def load(self, data: bytes) -> Image.Image:
        try:
            return image_tools.load_image(data, self.max_pixels)
        except image_tools.ImageError as exc:
            raise MediaError(str(exc)) from exc

    def first_frame(self, video: bytes) -> bytes:
        try:
            frames = video_tools.extract_frames(video, count=1, max_seconds=5)
        except video_tools.VideoToolError as exc:
            raise MediaError(str(exc)) from exc
        if not frames:
            raise MediaError("no frame in video")
        return frames[0]

    def phash(self, picture: Image.Image) -> str:
        return image_tools.phash(picture)

    def hamming(self, a: str, b: str) -> int:
        return image_tools.hamming(a, b)

    def similarity(self, a: Image.Image, b: Image.Image) -> float:
        return image_tools.similarity(a, b)

    def changed_regions(self, original: Image.Image, suspect: Image.Image) -> image_tools.ChangedRegions:
        return image_tools.changed_regions(original, suspect)

    def to_jpeg(self, picture: Image.Image) -> bytes:
        return image_tools.to_jpeg(picture)


class FfmpegVideoTools:
    def frames(self, video: bytes, count: int) -> list[bytes]:
        try:
            return video_tools.extract_frames(video, count=count)
        except video_tools.VideoToolError as exc:
            raise MediaError(str(exc)) from exc

    def audio(self, video: bytes) -> bytes | None:
        try:
            return video_tools.extract_audio(video)
        except video_tools.VideoToolError as exc:
            raise MediaError(str(exc)) from exc
