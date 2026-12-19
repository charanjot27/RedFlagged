"""Amazon Comprehend: which language a message is in, and where personal data is.

Neither decides anything about scams. The language picks how we answer; personal data powers
privacy notes ("don't forward your card number") and better redaction of training data.
"""

from __future__ import annotations

from typing import Any

from redflagged.adapters.aws_errors import call
from redflagged.application.ports import PersonalData

MAX_LANGUAGE_BYTES = 4900  # DetectDominantLanguage takes up to 100 KB; the start is enough
MAX_PII_BYTES = 90_000  # DetectPiiEntities limit is 100 KB of UTF-8
MIN_LANGUAGE_SCORE = 0.6
MIN_PII_SCORE = 0.8

#: Comprehend PII types -> our kinds. Unlisted types are ignored.
PII_KINDS = {
    "CREDIT_DEBIT_NUMBER": "card",
    "CREDIT_DEBIT_CVV": "cvv",
    "BANK_ACCOUNT_NUMBER": "bank_account",
    "INTERNATIONAL_BANK_ACCOUNT_NUMBER": "bank_account",
    "BANK_ROUTING": "bank_account",
    "PIN": "pin",
    "PASSWORD": "password",
    "IN_AADHAAR": "aadhaar",
    "IN_PERMANENT_ACCOUNT_NUMBER": "pan",
    "IN_VOTER_NUMBER": "id",
    "IN_NREGA": "id",
    "PASSPORT_NUMBER": "id",
    "DRIVER_ID": "id",
    "NAME": "name",
    "ADDRESS": "address",
    "EMAIL": "email",
    "PHONE": "phone",
}


def _clip(text: str, max_bytes: int) -> str:
    return text.encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore")


class ComprehendLanguageDetector:
    def __init__(self, client: Any) -> None:
        self.client = client

    def detect(self, text: str) -> str | None:
        clipped = _clip(text, MAX_LANGUAGE_BYTES)
        if not clipped.strip():
            return None
        resp = call("comprehend", self.client.detect_dominant_language, Text=clipped)
        best = max(resp.get("Languages", []), key=lambda lang: lang.get("Score", 0), default=None)
        if not best or best.get("Score", 0) < MIN_LANGUAGE_SCORE:
            return None
        code: str = str(best.get("LanguageCode", "")).split("-")[0]
        return code or None


class ComprehendPersonalData:
    """PersonalDataFinder. Comprehend PII reads English text (Hindi script is not supported)."""

    def __init__(self, client: Any, language_code: str = "en") -> None:
        self.client = client
        self.language_code = language_code

    def find(self, text: str) -> list[PersonalData]:
        clipped = _clip(text, MAX_PII_BYTES)
        if not clipped.strip():
            return []
        resp = call(
            "comprehend", self.client.detect_pii_entities, Text=clipped, LanguageCode=self.language_code
        )
        found = []
        for entity in resp.get("Entities", []):
            kind = PII_KINDS.get(str(entity.get("Type")))
            if kind and entity.get("Score", 0) >= MIN_PII_SCORE:
                found.append(PersonalData(kind, int(entity["BeginOffset"]), int(entity["EndOffset"])))
        return found
