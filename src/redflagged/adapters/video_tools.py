"""Frames and sound from a video with ffmpeg, inside a temporary folder that is always removed."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


class VideoToolError(RuntimeError):
    pass


def _ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if path is None:
        raise VideoToolError("ffmpeg is not installed; video checks need it")
    return path


def _run(args: list[str], timeout: float) -> None:
    try:
        subprocess.run(args, check=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise VideoToolError("ffmpeg took too long") from exc
    except subprocess.CalledProcessError as exc:
        raise VideoToolError(f"ffmpeg failed: {exc.stderr.decode(errors='replace')[-300:]}") from exc


def extract_frames(video: bytes, count: int = 8, max_seconds: float = 60, timeout: float = 60) -> list[bytes]:
    """Up to ``count`` PNG frames spread over the first ``max_seconds`` of the video.

    PNG in RGB avoids the colour-range rules that newer ffmpeg versions enforce for JPEG output.
    """
    ffmpeg = _ffmpeg()
    with tempfile.TemporaryDirectory(prefix="rf-video-") as tmp:
        src = Path(tmp) / "input.bin"
        src.write_bytes(video)
        fps = max(count / max_seconds, 0.05)
        _run(
            [
                ffmpeg,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-t",
                str(max_seconds),
                "-i",
                str(src),
                "-vf",
                f"fps={fps:.4f},scale='min(1280,iw)':-2,format=rgb24",
                "-frames:v",
                str(count),
                str(Path(tmp) / "frame-%03d.png"),
            ],
            timeout,
        )
        frames = sorted(Path(tmp).glob("frame-*.png"))
        if not frames:  # very short clip: take the first frame
            _run(
                [
                    ffmpeg,
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-i",
                    str(src),
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    str(Path(tmp) / "frame-001.png"),
                ],
                timeout,
            )
            frames = sorted(Path(tmp).glob("frame-*.png"))
        return [f.read_bytes() for f in frames[:count]]


def extract_audio(video: bytes, max_seconds: float = 60, timeout: float = 60) -> bytes | None:
    """16 kHz mono WAV of the sound track, or None if the video has no sound."""
    ffmpeg = _ffmpeg()
    with tempfile.TemporaryDirectory(prefix="rf-audio-") as tmp:
        src = Path(tmp) / "input.bin"
        dst = Path(tmp) / "audio.wav"
        src.write_bytes(video)
        try:
            _run(
                [
                    ffmpeg,
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-t",
                    str(max_seconds),
                    "-i",
                    str(src),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    str(dst),
                ],
                timeout,
            )
        except VideoToolError:
            return None
        return dst.read_bytes() if dst.exists() and dst.stat().st_size > 44 else None
