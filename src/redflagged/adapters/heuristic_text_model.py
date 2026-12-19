"""A transparent keyword-and-pattern scorer: the baseline until MuRIL is trained.

It covers English, Hindi (Devanagari), Punjabi (Gurmukhi) and Hinglish. Every point it gives
can be traced to a word list below. It is not a trained model: its scores are not probabilities
and its quality has not been measured on real data. Swap it for ``SageMakerTextModel`` once
models/muril/train.py has produced a model that passes models/muril/evaluate.py.
"""

from __future__ import annotations

import math
import re

from redflagged.application.text_signals import (
    asks_for_secret,
    demands_money,
    normalise,
    threatens_arrest,
    urgency_score,
)

SCAM_LABELS = ("bank_kyc", "prize", "job", "threat", "delivery", "family_emergency", "other_scam")

_KEYWORDS: dict[str, tuple[str, ...]] = {
    "bank_kyc": (
        "kyc",
        "pan card",
        "aadhaar",
        "aadhar",
        "account blocked",
        "account will be blocked",
        "suspended",
        "debit card",
        "credit card",
        "net banking",
        "update your",
        "re-kyc",
        "bank account",
        "sim block",
        "electricity",
        "bijli",
        "connection will be cut",
        "khata band",
        "card band",
        "केवाईसी",
        "खाता बंद",
        "खाता",
        "आधार",
        "पैन",
        "बिजली",
        "कनेक्शन कट",
        "ਕੇਵਾਈਸੀ",
        "ਖਾਤਾ ਬੰਦ",
        "ਖਾਤਾ",
        "ਆਧਾਰ",
        "ਬਿਜਲੀ",
    ),
    "prize": (
        "won",
        "winner",
        "lottery",
        "lucky draw",
        "prize",
        "cashback",
        "reward",
        "gift",
        "kbc",
        "claim",
        "jeeta",
        "jeete",
        "inaam",
        "lucky",
        "selected",
        "जीता",
        "जीते",
        "इनाम",
        "लॉटरी",
        "लकी ड्रा",
        "उपहार",
        "ਜਿੱਤ",
        "ਇਨਾਮ",
        "ਲਾਟਰੀ",
    ),
    "job": (
        "part time",
        "part-time",
        "work from home",
        "daily income",
        "earn",
        "per day",
        "like videos",
        "youtube likes",
        "task",
        "telegram group",
        "hiring",
        "salary",
        "ghar baithe",
        "kamaayein",
        "kamao",
        "घर बैठे",
        "कमाएं",
        "कमाई",
        "नौकरी",
        "ਘਰ ਬੈਠੇ",
        "ਕਮਾਈ",
        "ਨੌਕਰੀ",
    ),
    "threat": (
        "digital arrest",
        "arrest",
        "cbi",
        "police",
        "customs",
        "narcotics",
        "drugs",
        "money laundering",
        "warrant",
        "court",
        "fir",
        "trai",
        "illegal",
        "case registered",
        "giraftar",
        "jail",
        "गिरफ्तार",
        "डिजिटल अरेस्ट",
        "पुलिस",
        "वारंट",
        "जेल",
        "ਗ੍ਰਿਫ਼ਤਾਰ",
        "ਪੁਲਿਸ",
        "ਜੇਲ੍ਹ",
    ),
    "delivery": (
        "parcel",
        "courier",
        "delivery",
        "shipment",
        "fedex",
        "dhl",
        "india post",
        "address incomplete",
        "redelivery",
        "package",
        "pending delivery",
        "पार्सल",
        "कूरियर",
        "डिलीवरी",
        "ਪਾਰਸਲ",
        "ਡਿਲੀਵਰੀ",
    ),
    "family_emergency": (
        "accident",
        "hospital",
        "new number",
        "my new number",
        "lost my phone",
        "in trouble",
        "emergency",
        "help me",
        "urgent money",
        "mera naya number",
        "musibat",
        "दुर्घटना",
        "अस्पताल",
        "नया नंबर",
        "मुसीबत",
        "ਹਸਪਤਾਲ",
        "ਨਵਾਂ ਨੰਬਰ",
        "ਮੁਸੀਬਤ",
    ),
    "other_scam": (
        "investment",
        "double your money",
        "guaranteed return",
        "crypto",
        "bitcoin",
        "trading tips",
        "stock tips",
        "loan approved",
        "instant loan",
        "refund",
        "income tax refund",
        "screen share",
        "anydesk",
        "teamviewer",
        "quicksupport",
        "apk",
        "download this app",
        "paisa double",
        "निवेश",
        "पैसा डबल",
        "लोन",
        "रिफंड",
        "ਨਿਵੇਸ਼",
        "ਲੋਨ",
    ),
}

# How family members address each other. Normal in family chats: they only count towards a "family
# emergency" scam when the message also pushes (money, urgency, a code).
_FAMILY_ADDRESS = ("mummy", "mumma", "mom", "maa", "papa", "dad", "beta", "beti", "bhaiya", "didi")

_LINK = re.compile(r"(?i)(https?://|www\.|\bbit\.ly\b|\btinyurl\b|\.apk\b)")


def _hits(text: str, words: tuple[str, ...]) -> int:
    count = 0
    for word in words:
        w = word.casefold()
        if w.isascii():
            if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text):
                count += 1
        elif w in text:
            count += 1
    return count


def _squash(x: float) -> float:
    return round(1 - math.exp(-x), 4)


class HeuristicTextModel:
    version = "heuristic-1"

    def score(self, text: str) -> dict[str, float]:
        low = normalise(text).casefold()
        raw = {label: 0.45 * _hits(low, words) for label, words in _KEYWORDS.items()}

        secret = asks_for_secret(text) is not None
        money = demands_money(text)
        link = bool(_LINK.search(low))
        urgency = urgency_score(text)
        if threatens_arrest(text):
            raw["threat"] += 0.4
            if money:
                raw["threat"] += 0.8

        pressure = 0.5 * urgency + (0.6 if money else 0.0) + (0.9 if secret else 0.0) + (0.3 if link else 0.0)
        if pressure:
            raw["family_emergency"] += 0.45 * _hits(low, _FAMILY_ADDRESS)
        best = max(raw, key=lambda k: raw[k])
        scores = {}
        for label, value in raw.items():
            boost = pressure if label == best and value > 0 else pressure * 0.3
            scores[label] = _squash(value + boost)
        if all(v == 0 for v in raw.values()) and pressure:
            scores["other_scam"] = _squash(pressure)
        scores["normal"] = round(1 - max(scores.values()), 4)
        return scores
