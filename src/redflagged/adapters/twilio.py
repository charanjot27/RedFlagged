"""Twilio: webhook signatures, the answers we give on our number (TwiML), and its audio frames.

Docs: request validation (HMAC-SHA1 of the URL plus sorted POST parameters, keyed with the account's
auth token) and Media Streams (8 kHz mu-law audio as base64 in JSON messages over a WebSocket).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import sys
from array import array
from collections.abc import Iterable, Mapping
from typing import Any
from xml.sax.saxutils import escape, quoteattr

# Said to everyone on the call, several times, so the other person hears it after the merge too.
ANNOUNCE_EN = "This call is being checked for fraud by Red Flagged. Audio is not recorded."
ANNOUNCE_HI = "यह कॉल धोखाधड़ी से बचाने के लिए Red Flagged द्वारा जाँची जा रही है। आवाज़ रिकॉर्ड नहीं की जाती।"
ASK_CODE_EN = "Welcome to Red Flagged. Please enter your six digit code, then press hash."
REFUSE_EN = "This code is not valid. Please ask for a new code in the Red Flagged app. Goodbye."
ANNOUNCE_GAP_SECONDS = 20  # time for the user to tap Merge between announcements


def signature(auth_token: str, url: str, params: Iterable[tuple[str, str]]) -> str:
    data = url + "".join(k + v for k, v in sorted(params))
    digest = hmac.new(auth_token.encode(), data.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def valid_request(auth_token: str, url: str, params: Iterable[tuple[str, str]], given: str | None) -> bool:
    if not auth_token or not given:
        return False
    return hmac.compare_digest(signature(auth_token, url, params), given)


class TwilioLine:
    """Implements the CallLine port with TwiML."""

    content_type = "text/xml"

    def ask_for_code(self, action_url: str) -> str:
        return _twiml(
            f'<Gather input="dtmf" numDigits="6" finishOnKey="#" timeout="15" action={quoteattr(action_url)}>'
            f'<Say language="en-IN">{escape(ASK_CODE_EN)}</Say></Gather>'
            f'<Say language="en-IN">{escape(REFUSE_EN)}</Say><Hangup/>'
        )

    def protect(self, stream_url: str, session_id: str, stream_token: str, max_seconds: int) -> str:
        announce = (
            f'<Say language="en-IN">{escape(ANNOUNCE_EN)}</Say>'
            f'<Say language="hi-IN">{escape(ANNOUNCE_HI)}</Say>'
        )
        repeats = "".join(f'<Pause length="{ANNOUNCE_GAP_SECONDS}"/>{announce}' for _ in range(2))
        remaining = max(60, max_seconds - 3 * ANNOUNCE_GAP_SECONDS)
        return _twiml(
            f"<Start><Stream url={quoteattr(stream_url)}>"
            f'<Parameter name="session" value={quoteattr(session_id)}/>'
            f'<Parameter name="token" value={quoteattr(stream_token)}/>'
            f"</Stream></Start>"
            f"{announce}{repeats}"
            f'<Pause length="{remaining}"/><Hangup/>'
        )

    def refuse(self) -> str:
        return _twiml(f'<Say language="en-IN">{escape(REFUSE_EN)}</Say><Hangup/>')


def _twiml(body: str) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>'


# -- Media Streams ----------------------------------------------------------------------------


def _ulaw_to_pcm(byte: int) -> int:
    u = ~byte & 0xFF
    sign, exponent, mantissa = u & 0x80, (u >> 4) & 0x07, u & 0x0F
    sample = (((mantissa << 3) + 0x84) << exponent) - 0x84
    return -sample if sign else sample


_ULAW = array("h", (_ulaw_to_pcm(b) for b in range(256)))


def ulaw_to_pcm16(data: bytes) -> bytes:
    """G.711 mu-law (8-bit) to 16-bit little-endian PCM, the format Transcribe expects."""
    out = array("h", (_ULAW[b] for b in data))
    if sys.byteorder != "little":  # pragma: no cover - big-endian machines only
        out.byteswap()
    return out.tobytes()


def stream_event(message: Mapping[str, Any]) -> tuple[str, Any]:
    """('start', {session, token}) | ('media', pcm16 bytes) | ('stop', None) | ('other', None)."""
    event = str(message.get("event") or "")
    if event == "start":
        params = (message.get("start") or {}).get("customParameters") or {}
        return "start", {"session": str(params.get("session") or ""), "token": str(params.get("token") or "")}
    if event == "media":
        payload = str((message.get("media") or {}).get("payload") or "")
        return "media", ulaw_to_pcm16(base64.b64decode(payload, validate=False))
    if event == "stop":
        return "stop", None
    return "other", None
