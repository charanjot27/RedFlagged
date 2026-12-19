"""Remove personal details from collected messages before anyone labels or trains on them.

Replaces phone numbers, e-mail and UPI addresses, card/Aadhaar/account numbers and codes with
placeholders, keeping the shape of the message (a scam still "asks for <CODE>"). Names cannot be
found reliably by rules; Amazon Comprehend finds many (RF_USE_AWS_AI=1), but a person must still read
every row before it is used (models/data/README.md).
"""

from __future__ import annotations

import logging
import re

from redflagged.application.ports import PersonalDataFinder

log = logging.getLogger(__name__)

_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), "<EMAIL>"),
    (re.compile(r"(?i)\b[\w.-]{2,}@(?:ok)?[a-z]{2,}\b"), "<UPI>"),
    (re.compile(r"(?i)\bhttps?://\S+|\bwww\.\S+"), "<LINK>"),
    (re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), "<NUMBER>"),
    (re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b"), "<NUMBER>"),
    (re.compile(r"(?:\+|\b00)?\b91[ -]?[6-9]\d{4}[ -]?\d{5}\b|\b[6-9]\d{4}[ -]?\d{5}\b"), "<PHONE>"),
    (re.compile(r"\b\d{9,12}\b"), "<NUMBER>"),
    # Codes and PINs, but not amounts ("Rs 5000", "₹ 5000") or years: those carry no identity.
    (
        re.compile(r"(?i)(?<![₹$])(?<!₹ )(?<!rs )(?<!rs\.)(?<!rs\. )(?<!rs)\b(?!(?:19|20)\d{2}\b)\d{4,8}\b"),
        "<CODE>",
    ),
)


def redact(text: str, finder: PersonalDataFinder | None = None) -> str:
    """Rules first; then an optional finder (Amazon Comprehend PII), which also catches names."""
    for pattern, placeholder in _RULES:
        text = pattern.sub(placeholder, text)
    if finder is None:
        return text
    try:
        spans = sorted(finder.find(text), key=lambda p: p.start, reverse=True)
    except Exception as exc:
        log.warning("personal data finder failed (%s); rules only", type(exc).__name__)
        return text
    last = len(text) + 1
    for span in spans:
        if 0 <= span.start < span.end <= min(last, len(text)):
            text = f"{text[: span.start]}<{span.kind.upper()}>{text[span.end :]}"
            last = span.start
    return text
