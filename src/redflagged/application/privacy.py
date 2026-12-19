"""Privacy notes: "this message contains your card number, don't forward it".

Separate from the verdict: a forward that carries personal data is not a scam signal, but the
person should not pass it on. Rules find the common Indian formats; an optional finder (Amazon
Comprehend PII) adds what rules miss. Only kinds that hurt when shared are reported; phone numbers
and e-mail addresses are not (scam messages are full of the scammer's own).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable

from redflagged.application.ports import PersonalDataFinder

log = logging.getLogger(__name__)

#: Reported kinds, in the order notes are shown.
SENSITIVE_KINDS = ("otp", "pin", "password", "cvv", "card", "bank_account", "aadhaar", "pan")


def _luhn(digits: str) -> bool:
    total, parity = 0, len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


_VERHOEFF_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_VERHOEFF_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def _verhoeff(digits: str) -> bool:
    check = 0
    for i, ch in enumerate(reversed(digits)):
        check = _VERHOEFF_D[check][_VERHOEFF_P[i % 8][int(ch)]]
    return check == 0


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


_RULES: tuple[tuple[str, re.Pattern[str], Callable[[str], bool]], ...] = (
    (
        "otp",
        re.compile(r"(?i)\b(otp|one[ -]?time (password|code)|verification code)\b\D{0,20}\b\d{4,8}\b"),
        bool,
    ),
    ("pin", re.compile(r"(?i)\b(atm |upi )?pin\b\s*(is|:|-|=)\s*\d{4,6}\b"), bool),
    ("password", re.compile(r"(?i)\b(password|passcode|pwd)\b\s*(is|:|-|=)\s*\S{4,}"), bool),
    ("cvv", re.compile(r"(?i)\b(cvv|cvc)\b\D{0,6}\b\d{3,4}\b"), bool),
    ("card", re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), lambda m: _luhn(_digits(m))),
    (
        "bank_account",
        re.compile(r"(?i)\b(a/?c|acct|account)\s*(no\.?|number|num)?\s*[:#-]?\s*\d{9,18}\b"),
        bool,
    ),
    ("aadhaar", re.compile(r"\b[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}\b"), lambda m: _verhoeff(_digits(m))),
    ("pan", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), bool),
)


def find_personal_data(text: str | None, finder: PersonalDataFinder | None = None) -> tuple[str, ...]:
    """Kinds of sensitive personal data in ``text`` (keys of ``SENSITIVE_KINDS``), most urgent first."""
    if not text or not text.strip():
        return ()
    found: set[str] = set()
    for kind, pattern, valid in _RULES:
        if any(valid(m.group(0)) for m in pattern.finditer(text)):
            found.add(kind)
    if finder is not None:
        try:
            found.update(p.kind for p in finder.find(text))
        except Exception as exc:  # a missing service never hides the rules' notes
            log.warning("personal data finder failed: %s", type(exc).__name__)
    return tuple(kind for kind in SENSITIVE_KINDS if kind in found)
