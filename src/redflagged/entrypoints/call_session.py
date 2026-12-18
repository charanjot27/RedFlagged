"""Short-lived permissions for live call mode (component 1).

* A signed session token for our /calls WebSocket (5 minutes to connect).
* A presigned Amazon Transcribe Streaming address, so audio goes from the browser straight to
  Transcribe. Audio never passes through or stays on our servers.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from typing import Any
from urllib.parse import urlencode

SESSION_SECONDS = 300
TRANSCRIBE_LANGUAGES = {"en": "en-IN", "hi": "hi-IN", "hinglish": "hi-IN", "pa": "hi-IN"}


def session_secret(fingerprint_key: bytes) -> bytes:
    return hmac.new(fingerprint_key, b"redflagged-call-session-v1", hashlib.sha256).digest()


def issue_token(secret: bytes, now: float | None = None, seconds: int = SESSION_SECONDS) -> str:
    session_id = secrets.token_urlsafe(12)
    expires = int((now if now is not None else time.time()) + seconds)
    payload = f"{session_id}.{expires}"
    sig = (
        base64.urlsafe_b64encode(hmac.new(secret, payload.encode(), hashlib.sha256).digest())
        .decode()
        .rstrip("=")
    )
    return f"{payload}.{sig}"


def verify_token(secret: bytes, token: str, now: float | None = None) -> str | None:
    """Returns the session id if the token is genuine and unexpired."""
    try:
        session_id, expires, sig = token.split(".")
        expected = base64.urlsafe_b64encode(
            hmac.new(secret, f"{session_id}.{expires}".encode(), hashlib.sha256).digest()
        ).decode()
        if not hmac.compare_digest(expected.rstrip("="), sig):
            return None
        if int(expires) < (now if now is not None else time.time()):
            return None
        return session_id
    except (ValueError, AttributeError):
        return None


def transcribe_url(credentials: Any, region: str, language: str, seconds: int = SESSION_SECONDS) -> str:
    """SigV4 query-signed wss:// address for Amazon Transcribe Streaming (16 kHz PCM)."""
    from botocore.auth import SigV4QueryAuth
    from botocore.awsrequest import AWSRequest

    query = urlencode(
        {
            "language-code": TRANSCRIBE_LANGUAGES.get(language, "en-IN"),
            "media-encoding": "pcm",
            "sample-rate": "16000",
        }
    )
    url = f"https://transcribestreaming.{region}.amazonaws.com:8443/stream-transcription-websocket?{query}"
    request = AWSRequest(method="GET", url=url)
    SigV4QueryAuth(credentials, "transcribe", region, expires=seconds).add_auth(request)
    return str(request.url).replace("https://", "wss://", 1)
