"""Component 14: verdict and reply.

1. ``decide()`` has already set the verdict (rules decide).
2. The explainer (Bedrock) may rewrite the reasons in simple words. It only gets the verdict and
   the evidence, never an instruction to judge.
3. Code checks its wording. If it says "safe", adds a link, or talks like a different verdict,
   a ready-written message is used instead.
4. The speaker (Polly) reads the answer out. 5. Danger adds the 1930 helpline.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from redflagged.application import wording
from redflagged.application.ports import Explainer, Speaker, Translator
from redflagged.domain.items import ItemKind
from redflagged.domain.verdict import Verdict

log = logging.getLogger(__name__)

MAX_EXPLANATION_CHARS = 900
MAX_SPOKEN_CHARS = 1200

# Words that would promise safety. We never say "safe", in any language we serve.
_SAFE_WORDS = re.compile(
    r"(?i)(\bsafe\b|\bsafely\b|\bharmless\b|\bgenuine\b|\blegit(imate)?\b|\btrustworthy\b|\b100\s*%|"
    r"\bsurakshit\b|\bsuraksheet\b|सुरक्षित|ਸੁਰੱਖਿਅਤ|\bno risk\b|\bkoi khatra nahi\b|कोई ख़तरा नहीं|कोई खतरा नहीं)"
)
_LINK_RE = re.compile(r"(?i)(https?://|www\.|\b[a-z0-9-]+\.(com|in|net|org|xyz|top|info|co|io|app|link)\b)")
_VERDICT_WORDS: dict[Verdict, re.Pattern[str]] = {
    Verdict.DANGER: re.compile(
        r"(?i)(\bdanger(ous)?\b|\bscam\b|\bfraud\b|ख़तरा|खतरा|ਖ਼ਤਰਾ|\bkhatra\b|\bfalse\b)"
    ),
    Verdict.NOT_SURE: re.compile(r"(?i)(not sure|pakka nahi|पक्का नहीं|ਪੱਕਾ ਨਹੀਂ|uncertain)"),
    Verdict.NOTHING_BAD_FOUND: re.compile(
        r"(?i)(nothing bad|kuch bura nahi|कुछ बुरा नहीं|ਕੁਝ ਮਾੜਾ ਨਹੀਂ|no problem|all clear|\bfine\b|\bokay\b)"
    ),
}


@dataclass(frozen=True)
class Outcome:
    job_id: str
    kind: ItemKind
    verdict: Verdict
    reasons: tuple[str, ...]
    rules_version: str
    model_version: str
    checked_at: float
    is_news: bool = False
    fact_checked_false: bool = False
    failed_checks: tuple[str, ...] = ()
    video_key: str | None = None
    artifacts: dict[str, str] = field(default_factory=dict)
    privacy_notes: tuple[str, ...] = ()  # kinds of personal data in the item; never part of the verdict

    def to_dict(self) -> dict[str, object]:
        return {
            "job_id": self.job_id,
            "kind": self.kind.value,
            "verdict": self.verdict.value,
            "reasons": list(self.reasons),
            "rules_version": self.rules_version,
            "model_version": self.model_version,
            "checked_at": self.checked_at,
            "is_news": self.is_news,
            "fact_checked_false": self.fact_checked_false,
            "failed_checks": list(self.failed_checks),
            "video_key": self.video_key,
            "artifacts": dict(self.artifacts),
            "privacy_notes": list(self.privacy_notes),
        }

    @classmethod
    def from_dict(cls, d: dict[str, object]) -> Outcome:
        return cls(
            job_id=str(d["job_id"]),
            kind=ItemKind(str(d["kind"])),
            verdict=Verdict(str(d["verdict"])),
            reasons=_strings(d.get("reasons")),
            rules_version=str(d.get("rules_version", "")),
            model_version=str(d.get("model_version", "")),
            checked_at=float(d.get("checked_at", 0) or 0),  # type: ignore[arg-type]
            is_news=bool(d.get("is_news", False)),
            fact_checked_false=bool(d.get("fact_checked_false", False)),
            failed_checks=_strings(d.get("failed_checks")),
            video_key=str(d["video_key"]) if d.get("video_key") else None,
            artifacts={str(k): str(v) for k, v in dict(d.get("artifacts") or {}).items()},  # type: ignore[call-overload]
            privacy_notes=_strings(d.get("privacy_notes")),
        )


def _strings(value: object) -> tuple[str, ...]:
    return tuple(str(v) for v in value) if isinstance(value, (list, tuple)) else ()


@dataclass(frozen=True)
class Reply:
    text: str
    audio: bytes | None = None
    video_key: str | None = None
    used_explainer: bool = False


def explanation_is_acceptable(text: str, verdict: Verdict, reasons: Sequence[str]) -> bool:
    """Code checks the AI's words. Any doubt means we use the ready-written message."""
    if not text or not text.strip() or len(text) > MAX_EXPLANATION_CHARS:
        return False
    if _SAFE_WORDS.search(text):
        return False
    allowed_links = " ".join(reasons).lower()
    for match in _LINK_RE.finditer(text):
        if match.group(0).lower() not in allowed_links:
            return False
    for other, pattern in _VERDICT_WORDS.items():
        # Words of another verdict are allowed only if our own evidence already uses them.
        if other is not verdict and pattern.search(text) and not any(pattern.search(r) for r in reasons):
            return False
    return True


#: Reasons are written in English; these languages get them translated (headlines are already).
TRANSLATED_LANGUAGES = frozenset({"hi", "pa"})


def translation_is_acceptable(original: str, translated: str) -> bool:
    """A machine translation of our own reason may not add safety promises or new links."""
    if not translated or not translated.strip() or len(translated) > 4 * len(original) + 40:
        return False
    if _SAFE_WORDS.search(translated) and not _SAFE_WORDS.search(original):
        return False
    allowed = original.lower()
    return all(m.group(0).lower() in allowed for m in _LINK_RE.finditer(translated))


@dataclass
class ReplyService:
    explainer: Explainer | None = None
    speaker: Speaker | None = None
    translator: Translator | None = None

    def compose(self, outcome: Outcome, language: str | None, speak: bool = True) -> Reply:
        lang = wording.lang(language)
        news = outcome.is_news
        # A trusted fact-check saying "false" is one STRONG signal. The verdict stays with the rules;
        # the news wording says plainly what the fact-checkers found (section 8.5).
        shown = Verdict.DANGER if news and outcome.fact_checked_false else outcome.verdict
        parts = [wording.headline(shown, lang, news=news)]

        body, used = self._body(outcome, lang)
        if body:
            parts.append(body)

        for kind in outcome.privacy_notes:
            note = wording.privacy_note(kind, lang)
            if note:
                parts.append(note)
        if outcome.verdict is Verdict.NOT_SURE and outcome.failed_checks:
            if "link" in outcome.failed_checks or "tool" in outcome.failed_checks:
                parts.append(wording.message("could_not_open", lang))
            if news and "news" in outcome.failed_checks:
                parts.append(wording.message("could_not_check_news", lang))
        if outcome.kind is ItemKind.VIDEO and outcome.verdict is not Verdict.NOTHING_BAD_FOUND:
            parts.append(wording.CALLBACK_ADVICE[lang])
        if outcome.verdict is Verdict.DANGER:
            parts.append(wording.HELPLINE[lang])

        text = "\n\n".join(parts)
        audio = self._speak(text, lang)
        return Reply(text=text, audio=audio, video_key=outcome.video_key, used_explainer=used)

    def _body(self, outcome: Outcome, lang: str) -> tuple[str, bool]:
        reasons = list(outcome.reasons)
        if not reasons:
            return "", False
        if self.explainer is not None:
            try:
                text = self.explainer.explain(outcome.verdict.value, reasons, lang, outcome.kind.value)
                if explanation_is_acceptable(text, outcome.verdict, reasons):
                    return text.strip(), True
                log.warning("explanation rejected by wording checks; using ready-written reply")
            except Exception:
                log.exception("explainer failed; using ready-written reply")
        bullets = "\n".join(f"• {self._translate(r, lang)}" for r in reasons[:6])
        return f"{wording.message('evidence_title', lang)}\n{bullets}", False

    def _translate(self, reason: str, lang: str) -> str:
        """Our English reason in the reader's language (Amazon Translate); English if anything fails."""
        if self.translator is None or lang not in TRANSLATED_LANGUAGES:
            return reason
        try:
            translated = self.translator.translate(reason, lang)
        except Exception as exc:
            log.warning("translation failed (%s); showing the English reason", type(exc).__name__)
            return reason
        if not translation_is_acceptable(reason, translated):
            log.warning("translation rejected by wording checks; showing the English reason")
            return reason
        return translated.strip()

    def _speak(self, text: str, lang: str) -> bytes | None:
        if self.speaker is None:
            return None
        try:
            spoken = re.sub(r"[🚩⚠️✅ℹ️•]", "", text)[:MAX_SPOKEN_CHARS]
            return self.speaker.speak(spoken, lang) or None
        except Exception:
            log.exception("speaker failed; sending text only")
            return None
