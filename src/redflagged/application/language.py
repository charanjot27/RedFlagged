"""Which language to answer in, when the person has not chosen one."""

from __future__ import annotations

import logging
import re

from redflagged.application.ports import LanguageDetector

log = logging.getLogger(__name__)

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_GURMUKHI = re.compile(r"[\u0A00-\u0A7F]")
# Hindi written in Latin letters ("Hinglish"). Two or more of these words is a strong hint.
_HINGLISH = re.compile(
    r"(?i)\b(hai|hain|nahi|nahin|kya|karo|kijiye|aap|aapka|aapke|aapki|bhejo|bhejiye|batao|bataiye|"
    r"jaldi|paise|paisa|mera|meri|tumhara|abhi|gaya|jayega|raha|rahi|wala|wali|kyun|kaise|yeh|woh)\b"
)


def pick_language(text: str | None, detector: LanguageDetector | None = None, default: str = "en") -> str:
    """One of en, hi, pa, hinglish. Script first (free), then the detector (Amazon Comprehend)."""
    text = (text or "").strip()
    if not text:
        return default
    letters = len(re.findall(r"\w", text)) or 1
    if len(_GURMUKHI.findall(text)) / letters > 0.3:
        return "pa"
    if len(_DEVANAGARI.findall(text)) / letters > 0.3:
        return "hi"
    if len(_HINGLISH.findall(text)) >= 2:
        return "hinglish"
    if detector is not None:
        try:
            code = detector.detect(text)
        except Exception as exc:
            log.warning("language detection failed: %s", type(exc).__name__)
            code = None
        if code in ("hi", "pa", "en"):
            return code
    return default
