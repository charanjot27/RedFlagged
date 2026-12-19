"""Fake celebrity endorsements: a famous face next to a money offer.

"Invest with Ratan Tata, earn 10x" ads are among the most common scams in India. A famous face
alone means nothing (news photos, film posters), so the face is looked up only when the picture's
words or caption push money, and only that combination is evidence. The face recogniser
(Amazon Rekognition) reports who is in the picture; the rule here decides it is a signal.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from redflagged.application.checks.base import timed
from redflagged.application.ports import BlobStore, FaceRecognizer, TransientError
from redflagged.domain.evidence import CheckResult, Evidence, Strength
from redflagged.domain.items import CheckName, Item

log = logging.getLogger(__name__)

#: Words that sell money. English, Hindi, Punjabi and Hinglish.
MONEY_OFFER = re.compile(
    r"(?i)(\binvest(ment|ing)?\b|\bprofits?\b|\breturns?\b|\btrading\b|\bcrypto\b|\bbitcoin\b|"
    r"\bdouble your\b|\bearn(ing)?s?\b|\bincome\b|\bgiveaway\b|\blottery\b|\bjackpot\b|\bfree (money|gift|"
    r"recharge|iphone)\b|\bguaranteed\b|\bdeposit\b|\bscheme\b|₹\s?\d|\brs\.?\s?\d|\$\s?\d|\blakh\b|\bcrore\b|"
    r"\bkamai\b|\bmunafa\b|\bpaisa\b|\bpaise\b|निवेश|मुनाफ़?ा|कमाई|लाख|करोड़|इनाम|ਨਿਵੇਸ਼|ਮੁਨਾਫ਼?ਾ|ਕਮਾਈ|ਲੱਖ|ਕਰੋੜ)"
)


@dataclass
class CelebEndorsementCheck:
    blobs: BlobStore
    faces: FaceRecognizer
    min_confidence: float = 90.0
    name: CheckName = CheckName.CELEB_ENDORSEMENT

    def run(self, item: Item) -> CheckResult:
        return timed(self.name, lambda: self._run(item))

    def _run(self, item: Item) -> CheckResult:
        words = "\n".join(t for t in (item.text, item.caption) if t)
        offer = MONEY_OFFER.search(words)
        if not offer or not item.blob_key:
            return CheckResult(check=self.name.value, completed=True)  # no money offer: nothing to ask
        try:
            faces = self.faces.famous_faces(self.blobs.get(item.blob_key))
        except TransientError:
            raise
        except Exception as exc:
            log.warning("face recognition failed: %s", type(exc).__name__)
            return CheckResult.failed(self.name.value, f"face recognition failed: {type(exc).__name__}")
        known = sorted((f for f in faces if f.confidence >= self.min_confidence), key=lambda f: -f.confidence)
        if not known:
            return CheckResult(check=self.name.value, completed=True)
        famous = known[0]
        reason = (
            f"This picture uses the face of a famous person ({famous.name}) to promote a money offer. "
            "Fake celebrity endorsements are a common scam."
        )
        details = {
            "person": famous.name,
            "confidence": round(famous.confidence, 1),
            "offer_word": offer.group(0),
        }
        return CheckResult(
            check=self.name.value,
            completed=True,
            evidence=(Evidence(self.name.value, Strength.STRONG, reason, details),),
        )
