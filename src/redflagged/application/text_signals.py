"""Shared, explainable text patterns for English, Hindi, Punjabi and Hinglish.

Pure standard library. Used by the message check, the live call guard and the news tone layer.
The key rule: a *request* for a secret is a signal; a *warning* about secrets is not.
"""

from __future__ import annotations

import re
import unicodedata

_PRIVATE_CODES = (
    r"(otp|o\.t\.p|one[\s-]?time[\s-]?password|pin|upi\s*pin|atm\s*pin|cvv|password|passcode|"
    r"verification\s*code|code|ओटीपी|पिन|पासवर्ड|ਓਟੀਪੀ|ਪਿੰਨ|ਪਾਸਵਰਡ)"
)
_CODE_NAMES = {
    "otp": "OTP",
    "o.t.p": "OTP",
    "ओटीपी": "OTP",
    "ਓਟੀਪੀ": "OTP",
    "pin": "PIN",
    "पिन": "PIN",
    "ਪਿੰਨ": "PIN",
    "cvv": "CVV",
    "password": "password",
    "पासवर्ड": "password",
    "ਪਾਸਵਰਡ": "password",
    "passcode": "password",
}

# Words that turn a sentence into a warning ("never share", "do not tell", "kisi ko na batayein").
_INDIC = "\u0900-\u0a7f"
_NEGATION = re.compile(
    r"(?i)(\bnever\b|\bdon'?t\b|\bdo not\b|\bdoes not\b|\bdoesn'?t\b|\bwill not\b|\bwon'?t\b|\bnot\b|"
    r"\bno one\b|\bnobody\b|\bnahi(n)?\b|\bna\b|\bmat\b|\bkabhi\b|\bkisi\s+ko\b|"
    rf"(?<![{_INDIC}])(कभी|मत|ना|न|नहीं|किसी\s+को|ਕਦੇ|ਨਾ|ਨਹੀਂ|ਕਿਸੇ\s+ਨੂੰ)(?![{_INDIC}]))"
)

_REQUEST_EN = re.compile(
    r"(?i)\b(share|tell|send|give|read\s+out|read|provide|forward|enter|type|confirm|say|repeat|"
    r"what\s+is|what'?s|check)\b[^.?!\n]{0,40}?\b"
    + _PRIVATE_CODES
    + r"\b|\b"
    + _PRIVATE_CODES
    + r"\b[^.?!\n]{0,25}?\b(please|now|immediately|quickly|batao|bataiye|bata do|"
    r"bhejo|bhejiye|bhej do|do|dijiye|boliye|bolo|share karo|share kijiye|kya aaya|kya hai|aaya hoga)\b"
)
_REQUEST_HI = re.compile(
    r"(ओटीपी|OTP|पिन|PIN|पासवर्ड|CVV)[^।?!\n]{0,25}?(बताइए|बताइये|बताएं|बताओ|बता\s*दो|बता\s*दीजिए|भेजिए|भेजें|"
    r"भेजो|भेज\s*दो|दीजिए|दें|शेयर\s*करें|शेयर\s*कीजिए|बोलिए|क्या\s*आया)"
)
_REQUEST_PA = re.compile(
    r"(ਓਟੀਪੀ|OTP|ਪਿੰਨ|PIN|ਪਾਸਵਰਡ|CVV)[^।?!\n]{0,25}?(ਦੱਸੋ|ਦੱਸ\s*ਦਿਓ|ਭੇਜੋ|ਭੇਜ\s*ਦਿਓ|ਦਿਓ|ਸ਼ੇਅਰ\s*ਕਰੋ|ਕੀ\s*ਆਇਆ)"
)

_ARREST = re.compile(
    r"(?i)(\barrest(ed)?\b|digital\s*arrest|\bwarrant\b|\bcbi\b|\bnarcotics\b|\bncb\b|\bcustoms\b|"
    r"\bpolice\s*(case|complaint|station|officer)\b|\bfir\b|\bmoney\s*laundering\b|\bcourt\s*case\b|"
    r"\bparcel\b[^.]{0,40}\b(drugs?|illegal)\b|\bdrugs?\b[^.]{0,40}\bparcel\b|\bjail\b|\bgiraftar\b|"
    r"गिरफ्तार|गिरफ़्तार|डिजिटल\s*अरेस्ट|वारंट|पुलिस|जेल|ਗ੍ਰਿਫ਼ਤਾਰ|ਗ੍ਰਿਫਤਾਰ|ਪੁਲਿਸ|ਜੇਲ੍ਹ)"
)
_MONEY = re.compile(
    r"(?i)(\b(pay|transfer|deposit|send)\b[^.?!\n]{0,30}\b(money|rs\.?|rupees|amount|₹|fee|fine|charges?|"
    r"upi|account)\b|\b(paise|paisa|rupaye)\b[^.?!\n]{0,20}\b(bhejo|bhejiye|transfer|daalo|jama)\b|"
    r"\bprocessing\s*fee\b|\bregistration\s*fee\b|\bsecurity\s*deposit\b|\bgift\s*card\b|₹\s?\d|rs\.?\s?\d|"
    r"पैसे\s*(भेजो|भेजिए|भेजें|ट्रांसफर)|जुर्माना|फीस|ਪੈਸੇ\s*(ਭੇਜੋ|ਭੇਜ\s*ਦਿਓ)|ਜੁਰਮਾਨਾ)"
)

TONE_WORDS: dict[str, dict[str, tuple[str, ...]]] = {
    "fear": {
        "en": ("arrest", "blocked", "suspended", "danger", "warning", "police", "jail", "death", "accident"),
        "hinglish": ("band ho jayega", "block", "giraftar", "khatra", "police", "jail"),
        "hi": ("बंद", "ब्लॉक", "गिरफ्तार", "ख़तरा", "खतरा", "पुलिस", "जेल", "मौत"),
        "pa": ("ਬੰਦ", "ਬਲਾਕ", "ਖ਼ਤਰਾ", "ਪੁਲਿਸ", "ਜੇਲ੍ਹ", "ਮੌਤ"),
    },
    "anger": {
        "en": ("shame", "traitor", "betrayal", "outrage", "wake up", "they are hiding"),
        "hinglish": ("sharam", "gaddar", "jaago"),
        "hi": ("शर्म", "गद्दार", "जागो", "धोखा"),
        "pa": ("ਸ਼ਰਮ", "ਗੱਦਾਰ", "ਜਾਗੋ", "ਧੋਖਾ"),
    },
    "greed": {
        "en": ("won", "winner", "lottery", "prize", "free", "cashback", "reward", "bonus", "lakh", "crore"),
        "hinglish": ("jeeta", "inaam", "muft", "free", "lottery"),
        "hi": ("जीत", "इनाम", "मुफ्त", "मुफ़्त", "लॉटरी", "लाख", "करोड़"),
        "pa": ("ਜਿੱਤ", "ਇਨਾਮ", "ਮੁਫ਼ਤ", "ਮੁਫਤ", "ਲਾਟਰੀ", "ਲੱਖ", "ਕਰੋੜ"),
    },
    "urgency": {
        "en": (
            "urgent",
            "immediately",
            "now",
            "today",
            "within 24 hours",
            "last chance",
            "expires",
            "hurry",
            "forward to all",
            "share before",
        ),
        "hinglish": ("turant", "jaldi", "abhi", "aaj hi", "forward karo"),
        "hi": ("तुरंत", "जल्दी", "अभी", "आज ही", "आखिरी मौका", "फॉरवर्ड करें"),
        "pa": ("ਤੁਰੰਤ", "ਜਲਦੀ", "ਹੁਣੇ", "ਅੱਜ ਹੀ", "ਆਖਰੀ ਮੌਕਾ"),
    },
}


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.?!।\n])\s*", text) if s.strip()]


def asks_for_secret(text: str) -> str | None:
    """Return the secret asked for ("OTP", "PIN", ...) if a sentence *requests* it, else None.

    A sentence that also contains a negation ("never share", "kisi ko na batayein") is a warning.
    """
    for sentence in _sentences(normalise(text)):
        for pattern in (_REQUEST_EN, _REQUEST_HI, _REQUEST_PA):
            match = pattern.search(sentence)
            if match is None:
                continue
            before_and_in = sentence[: match.end()] + " " + sentence[match.end() : match.end() + 25]
            if _NEGATION.search(before_and_in):
                continue
            return _secret_name(match.group(0))
    return None


def _secret_name(fragment: str) -> str:
    low = fragment.lower()
    for word, name in _CODE_NAMES.items():
        if word in low:
            return name
    return "OTP"


def threatens_arrest(text: str) -> bool:
    return bool(_ARREST.search(normalise(text)))


def demands_money(text: str) -> bool:
    return bool(_MONEY.search(normalise(text)))


def tone_hits(text: str) -> dict[str, list[str]]:
    """Tone words found, per tone. Tone is a CLUE only: it never decides anything."""
    low = normalise(text).casefold()
    found: dict[str, list[str]] = {}
    for tone, by_lang in TONE_WORDS.items():
        hits = sorted({w for words in by_lang.values() for w in words if _contains_word(low, w.casefold())})
        if hits:
            found[tone] = hits
    return found


def urgency_score(text: str) -> float:
    hits = tone_hits(text).get("urgency", [])
    return min(1.0, len(hits) / 3)


def _contains_word(text: str, word: str) -> bool:
    if word.isascii():
        return re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", text) is not None
    return word in text
