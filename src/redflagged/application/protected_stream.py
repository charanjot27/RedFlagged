"""Live audio of a protected call -> speech to text -> CallGuard warnings. Provider-neutral.

Audio frames pass straight through to the speech service; only finished sentences come back,
and only warnings are kept (application/call_protection.py). No audio is stored.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from redflagged.application.call_protection import CallProtection
from redflagged.application.ports import SpeechToText

log = logging.getLogger(__name__)

SAMPLE_RATE = 8000  # phone audio


async def run_protected_stream(
    protection: CallProtection,
    speech: SpeechToText,
    session_id: str,
    frames: AsyncIterator[bytes],
    language: str,
) -> int:
    """Runs until the audio ends or the 60-minute limit. Returns how many warnings were raised."""
    stream = await speech.open(SAMPLE_RATE, language)
    warnings = 0

    async def forward_audio() -> None:
        try:
            async for pcm in frames:
                if not await asyncio.to_thread(protection.is_active, session_id):
                    break
                await stream.send_audio(pcm)
        finally:
            await stream.finish()

    async def read_sentences() -> None:
        nonlocal warnings
        async for sentence in stream.sentences():
            alert = await asyncio.to_thread(protection.on_sentence, session_id, sentence)
            if alert is not None and alert["level"] == "WARN":
                warnings += 1

    try:
        await asyncio.gather(forward_audio(), read_sentences())
    except Exception:
        log.exception("protected call stream failed")
    finally:
        await asyncio.to_thread(protection.end, session_id)
    return warnings
