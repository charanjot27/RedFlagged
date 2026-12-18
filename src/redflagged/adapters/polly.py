"""Polly reads the answer out loud. If Polly is down or has no voice, the reply is text only."""

from __future__ import annotations

from typing import Any

# (voice, language code, engine). Polly has no Punjabi voice, so Punjabi replies are text only.
VOICES: dict[str, tuple[str, str, str]] = {
    "en": ("Kajal", "en-IN", "neural"),
    "hi": ("Kajal", "hi-IN", "neural"),
    "hinglish": ("Kajal", "hi-IN", "neural"),
}


class PollySpeaker:
    def __init__(self, client: Any) -> None:
        self.client = client

    def speak(self, text: str, language: str) -> bytes:
        voice = VOICES.get(language)
        if voice is None or not text.strip():
            return b""
        voice_id, code, engine = voice
        resp = self.client.synthesize_speech(
            Text=text[:2900], OutputFormat="mp3", VoiceId=voice_id, LanguageCode=code, Engine=engine
        )
        data: bytes = resp["AudioStream"].read()
        return data
