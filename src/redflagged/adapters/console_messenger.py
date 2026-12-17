"""A Messenger that records replies instead of sending them: used by the CLI and by tests."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field


@dataclass
class RecordingMessenger:
    texts: list[tuple[str, str]] = field(default_factory=list)
    videos: list[tuple[str, int]] = field(default_factory=list)
    audios: list[tuple[str, int]] = field(default_factory=list)
    echo: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def send_text(self, chat_id: str, text: str) -> None:
        with self._lock:
            self.texts.append((chat_id, text))
        if self.echo:
            print(text)

    def send_video(self, chat_id: str, data: bytes, caption: str = "") -> None:
        with self._lock:
            self.videos.append((chat_id, len(data)))

    def send_audio(self, chat_id: str, data: bytes, caption: str = "") -> None:
        with self._lock:
            self.audios.append((chat_id, len(data)))

    def texts_for(self, chat_id: str) -> list[str]:
        with self._lock:
            return [t for c, t in self.texts if c == chat_id]
