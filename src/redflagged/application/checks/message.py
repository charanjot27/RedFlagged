"""Component 2: scam message detection.

A request for a secret, or a scam score above the tested threshold, is STRONG evidence. On its
own that gives "Not sure" with the reason; it takes a second, independent check (for example
the link check) or proof to reach Danger. This check is one source, so it gives at most one
STRONG signal.
"""

from __future__ import annotations

from dataclasses import dataclass

from redflagged.application.checks.base import timed
from redflagged.application.ports import TextModel, TransientError
from redflagged.application.text_signals import asks_for_secret
from redflagged.domain.evidence import CheckResult, Evidence, Strength
from redflagged.domain.items import CheckName, Item

LABEL_REASONS: dict[str, str] = {
    "bank_kyc": "The message looks like a fake bank, KYC or bill warning",
    "prize": "The message looks like a fake prize or lottery",
    "job": "The message looks like a fake job or task offer",
    "threat": "The message threatens arrest or police action, a common scam",
    "delivery": "The message looks like a fake parcel or delivery notice",
    "family_emergency": "The message looks like a fake family emergency asking for money",
    "other_scam": "The message looks like a scam",
}
_TRANSIENT_HINTS = (
    "throttl",
    "timeout",
    "timed out",
    "temporar",
    "unavailable",
    "too many",
    "not ready",
    "503",
)


@dataclass
class MessageCheck:
    model: TextModel
    threshold: float = 0.6
    clue_threshold: float = 0.35
    name: CheckName = CheckName.MESSAGE

    def run(self, item: Item) -> CheckResult:
        return timed(self.name, lambda: self._run(item))

    def _run(self, item: Item) -> CheckResult:
        text = "\n".join(t for t in (item.text, item.caption) if t).strip()
        if not text:
            return CheckResult(check=self.name.value, completed=True)
        try:
            scores = self.model.score(text)
        except TransientError:
            raise
        except Exception as exc:
            if any(h in str(exc).lower() or h in type(exc).__name__.lower() for h in _TRANSIENT_HINTS):
                raise TransientError(str(exc)) from exc
            return CheckResult.failed(self.name.value, f"text model failed: {type(exc).__name__}")

        scam = {k: v for k, v in scores.items() if k in LABEL_REASONS}
        label = max(scam, key=lambda k: scam[k]) if scam else None
        score = scam[label] if label else 0.0
        details = {"label": label or "normal", "score": round(score, 3), "model": self.model.version}

        secret = asks_for_secret(text)
        if secret is not None:
            reason = f"The message asks for your {secret}. Banks and officials never ask for it"
            return self._one(Strength.STRONG, reason, {**details, "asks_for": secret})
        if label and score >= self.threshold:
            return self._one(Strength.STRONG, LABEL_REASONS[label], details)
        if label and score >= self.clue_threshold:
            return self._one(Strength.CLUE, f"{LABEL_REASONS[label]} (weak signal)", details)
        return CheckResult(check=self.name.value, completed=True)

    def _one(self, strength: Strength, reason: str, details: dict[str, object]) -> CheckResult:
        evidence = Evidence(check=self.name.value, strength=strength, reason=reason, details=details)
        return CheckResult(check=self.name.value, completed=True, evidence=(evidence,))
