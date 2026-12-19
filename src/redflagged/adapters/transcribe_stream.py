"""Amazon Transcribe streaming, for 'Add Red Flagged to the call'.

Audio is sent to Transcribe and only finished sentences come back. Nothing is stored. Needs the
optional `amazon-transcribe` package (pip install -e ".[telephony]") and AWS permission
transcribe:StartStreamTranscription. Not yet tested against AWS (see docs/calls.md).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any


class TranscribeSpeechStream:
    def __init__(self, stream: Any) -> None:
        self._stream = stream

    async def send_audio(self, pcm16: bytes) -> None:
        await self._stream.input_stream.send_audio_event(audio_chunk=pcm16)

    async def finish(self) -> None:
        await self._stream.input_stream.end_stream()

    async def sentences(self) -> AsyncIterator[str]:
        async for event in self._stream.output_stream:
            transcript = getattr(event, "transcript", None)
            for result in getattr(transcript, "results", None) or []:
                if result.is_partial or not result.alternatives:
                    continue
                text = (result.alternatives[0].transcript or "").strip()
                if text:
                    yield text


class TranscribeSpeechToText:
    def __init__(self, region: str) -> None:
        from amazon_transcribe.client import TranscribeStreamingClient

        self._client = TranscribeStreamingClient(region=region)

    async def open(self, sample_rate: int, language: str) -> TranscribeSpeechStream:
        stream = await asyncio.wait_for(
            self._client.start_stream_transcription(
                language_code=language, media_sample_rate_hz=sample_rate, media_encoding="pcm"
            ),
            timeout=15,
        )
        return TranscribeSpeechStream(stream)
