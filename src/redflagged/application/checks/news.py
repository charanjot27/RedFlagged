"""Component 5: fake news forwards, in five layers.

1 Tone      fear, anger, greed or urgency                      -> CLUE only, never decides
2 Claim     the main statement (Bedrock, or a built-in pick)    -> a short claim
3 Proof     trusted fact-checks that clearly say false, about
            *this* claim                                        -> STRONG
4 Source    links to very new websites                          -> CLUE
5 Verdict   the rules join the evidence (domain/verdict.py)

We never call news false because of its tone, and never invent a source: every link we show
comes from a fact-check search hit.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from redflagged.application.checks.base import timed
from redflagged.application.ports import (
    ClaimExtractor,
    DomainAge,
    FactCheckHit,
    FactCheckSearch,
    StanceModel,
    TextModel,
    TransientError,
)
from redflagged.application.text_signals import normalise, tone_hits
from redflagged.domain.evidence import CheckResult, Evidence, Strength
from redflagged.domain.items import CheckName, Item, extract_urls

log = logging.getLogger(__name__)

TRUSTED_FACT_CHECKERS: frozenset[str] = frozenset(
    {
        "altnews.in",
        "boomlive.in",
        "factly.in",
        "factchecker.in",
        "newschecker.in",
        "vishvasnews.com",
        "thequint.com",
        "indiatoday.in",
        "pib.gov.in",
        "factcheck.afp.com",
        "afp.com",
        "reuters.com",
        "logically.ai",
        "logicallyfacts.com",
        "newsmeter.in",
        "youturn.in",
        "newsmobile.in",
        "fullfact.org",
        "politifact.com",
        "snopes.com",
        "factcheck.org",
        "aajtak.in",
        "thelogicalindian.com",
        "dfrac.org",
        "newschecker.co",
    }
)

_FALSE_RATING = re.compile(
    r"(?i)(\bfalse\b|\bfake\b|\bmisleading\b|\bincorrect\b|\bpants on fire\b|\bfabricated\b|\bhoax\b|"
    r"\bscam\b|\bmorphed\b|\bedited\b|\baltered\b|\bdoctored\b|\bmissing context\b|\bwrong\b|\bbaseless\b|"
    r"गलत|ग़लत|झूठ|भ्रामक|फर्जी|फ़र्ज़ी|ਗਲਤ|ਝੂਠ|ਗੁਮਰਾਹਕੁੰਨ|ਫਰਜ਼ੀ)"
)
_NOT_FALSE = re.compile(r"(?i)\b(true|correct|accurate|mostly true)\b")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "of",
        "to",
        "in",
        "on",
        "for",
        "and",
        "or",
        "with",
        "by",
        "at",
        "from",
        "this",
        "that",
        "it",
        "its",
        "as",
        "has",
        "have",
        "had",
        "will",
        "would",
        "can",
        "could",
        "all",
        "any",
        "not",
        "no",
        "yes",
        "you",
        "your",
        "we",
        "our",
        "they",
        "their",
        "he",
        "she",
        "his",
        "her",
        "them",
        "i",
        "me",
        "my",
        "hai",
        "hain",
        "ka",
        "ki",
        "ke",
        "ko",
        "se",
        "mein",
        "par",
        "aur",
        "ye",
        "yeh",
        "wo",
        "woh",
        "tha",
        "thi",
        "bhi",
        "kya",
        "है",
        "हैं",
        "का",
        "की",
        "के",
        "को",
        "से",
        "में",
        "पर",
        "और",
        "यह",
        "वह",
        "था",
        "थी",
        "भी",
        "क्या",
        "ने",
        "ਹੈ",
        "ਹਨ",
        "ਦਾ",
        "ਦੀ",
        "ਦੇ",
        "ਨੂੰ",
        "ਤੋਂ",
        "ਵਿੱਚ",
        "ਤੇ",
        "ਅਤੇ",
        "ਇਹ",
        "ਉਹ",
        "ਸੀ",
        "ਵੀ",
        "ਕੀ",
        "ਨੇ",
    }
)
_TOKEN = re.compile(r"[\w\u0900-\u0a7f]+")
_CLAIMY = re.compile(r"(?i)(\d|%|₹|\b(will|has|have|is|are|announced|confirmed|banned|free|died|dead)\b|है|ਹੈ)")
NEW_DOMAIN_DAYS = 90


def tokens(text: str) -> set[str]:
    return {t for t in _TOKEN.findall(normalise(text).casefold()) if t not in _STOPWORDS and len(t) > 1}


def jaccard(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def pick_claim(text: str) -> str | None:
    """Built-in fallback for layer 2: the most claim-like sentence."""
    sentences = [s.strip() for s in re.split(r"(?<=[.?!।\n])\s+", normalise(text)) if len(s.split()) >= 4]
    sentences = [re.sub(r"https?://\S+", "", s).strip() for s in sentences]
    if not sentences:
        return None
    return max(sentences, key=lambda s: (len(_CLAIMY.findall(s)), len(tokens(s))))[:300]


def _site(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


@dataclass
class NewsCheck:
    search: FactCheckSearch | None
    claims: ClaimExtractor | None = None
    stance: StanceModel | None = None
    domain_age: DomainAge | None = None
    tone_model: TextModel | None = None
    trusted_publishers: frozenset[str] | None = None
    min_overlap: float = 0.35
    min_stance: float = 0.7
    name: CheckName = CheckName.NEWS

    def run(self, item: Item) -> CheckResult:
        return timed(self.name, lambda: self._run(item))

    def _run(self, item: Item) -> CheckResult:
        text = "\n".join(t for t in (item.text, item.caption) if t).strip()
        if not text:
            return CheckResult(check=self.name.value, completed=True)
        if self.search is None:
            return CheckResult.failed(self.name.value, "fact-check search is not configured")

        evidence: list[Evidence] = []
        tone = tone_hits(text)
        if tone:
            words = ", ".join(sorted(tone))
            evidence.append(
                self._ev(Strength.CLUE, f"The message is written to cause {words}", {"tone": tone})
            )

        claim = self._claim(text, item.language)
        if claim:
            try:
                hits = self.search.search(claim, item.language)
            except TransientError:
                raise
            except Exception as exc:
                log.warning("fact-check search failed: %s", exc)
                return CheckResult.failed(self.name.value, f"fact-check search failed: {type(exc).__name__}")
            proof = self._best_hit(claim, hits)
            if proof is not None:
                evidence.append(
                    self._ev(
                        Strength.STRONG,
                        f'Fact-checkers ({proof.publisher}) say this is false: "{proof.rating}"',
                        {
                            "url": proof.url,
                            "publisher": proof.publisher,
                            "rating": proof.rating,
                            "fact_check_claim": proof.claim,
                            "date": proof.date,
                        },
                    )
                )

        evidence.extend(self._young_sources(text))
        return CheckResult(check=self.name.value, completed=True, evidence=tuple(evidence))

    def _claim(self, text: str, language: str) -> str | None:
        if self.claims is not None:
            try:
                extracted = self.claims.extract(text, language)
                if extracted and extracted.strip():
                    return extracted.strip()[:300]
            except Exception:
                log.exception("claim extractor failed; using built-in pick")
        return pick_claim(text)

    def _best_hit(self, claim: str, hits: list[FactCheckHit]) -> FactCheckHit | None:
        trusted = self.trusted_publishers or TRUSTED_FACT_CHECKERS
        for hit in hits:
            site = _site(hit.url) or hit.publisher_site.lower()
            if not hit.url.startswith(("https://", "http://")):
                continue
            if not any(site == t or site.endswith("." + t) for t in trusted):
                continue
            if not _FALSE_RATING.search(hit.rating) or _NOT_FALSE.fullmatch(hit.rating.strip()):
                continue
            if self._same_claim(claim, hit.claim):
                return hit
        return None

    def _same_claim(self, claim: str, other: str) -> bool:
        if self.stance is not None:
            try:
                label, confidence = self.stance.stance(claim, other)
                return label == "agree" and confidence >= self.min_stance
            except Exception:
                log.exception("stance model failed; using word overlap")
        return jaccard(claim, other) >= self.min_overlap

    def _young_sources(self, text: str) -> list[Evidence]:
        if self.domain_age is None:
            return []
        found: list[Evidence] = []
        for domain in sorted({_site(u) for u in extract_urls(text)} - {""}):
            try:
                age = self.domain_age.age_days(domain)
            except Exception:
                log.warning("domain age lookup failed for a link")
                continue
            if age is not None and age < NEW_DOMAIN_DAYS:
                found.append(
                    self._ev(
                        Strength.CLUE, f"The website {domain} is only {age} days old", {"domain": domain}
                    )
                )
        return found

    def _ev(self, strength: Strength, reason: str, details: dict[str, object]) -> Evidence:
        return Evidence(check=self.name.value, strength=strength, reason=reason, details=details)
