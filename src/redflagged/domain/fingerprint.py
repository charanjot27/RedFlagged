"""Fingerprints let us answer a repeated item at once without keeping its content.

Links and messages use a keyed hash (HMAC-SHA256): a plain hash of a short message or phone
number is easy to guess. Files use SHA-256 of their bytes (the bytes are not guessable).
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Remove tracking codes only. Anything else in the query may change what the page shows.
_TRACKING_PARAMS = frozenset(
    {
        "fbclid",
        "gclid",
        "dclid",
        "gbraid",
        "wbraid",
        "msclkid",
        "yclid",
        "igshid",
        "mc_cid",
        "mc_eid",
        "_ga",
        "_gl",
        "ref_src",
        "si",
        "spm",
    }
)
_TRACKING_PREFIXES = ("utm_",)
_SPACE_RE = re.compile(r"\s+")


def clean_url(url: str) -> str:
    """Lower-case scheme and host, drop default port, fragment and tracking parameters."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower().rstrip(".")
    with contextlib.suppress(UnicodeError):
        host = host.encode("idna").decode("ascii") if host else host
    port = parts.port
    netloc = host
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"
    if parts.username or parts.password:
        # Keep user-info: "bank.com@evil.example" tricks are part of what we must judge.
        userinfo = parts.username or ""
        if parts.password:
            userinfo += f":{parts.password}"
        netloc = f"{userinfo}@{netloc}"
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in _TRACKING_PARAMS and not k.lower().startswith(_TRACKING_PREFIXES)
    ]
    path = parts.path or "/"
    return urlunsplit((scheme, netloc, path, urlencode(query, doseq=True), ""))


def tidy_text(text: str) -> str:
    """Normalise forms that look the same to people: Unicode, case, spaces, zero-width characters."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return _SPACE_RE.sub(" ", text).strip().casefold()


def keyed_hash(key: bytes, value: str) -> str:
    if len(key) < 16:
        raise ValueError("fingerprint key must be at least 16 bytes")
    return hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()


def file_fingerprint(data: bytes) -> str:
    return "file:" + hashlib.sha256(data).hexdigest()


def link_fingerprint(key: bytes, url: str) -> str:
    return "link:" + keyed_hash(key, clean_url(url))


def text_fingerprint(key: bytes, text: str) -> str:
    return "text:" + keyed_hash(key, tidy_text(text))


def number_fingerprint(key: bytes, phone: str) -> str:
    digits = re.sub(r"\D", "", phone)[-10:]
    return "num:" + keyed_hash(key, digits)
