"""Rules decide. AI explains. This module is the only place a verdict is made."""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum

from redflagged.domain.evidence import CheckResult, Strength

RULES_VERSION = "2026.12.1"


class Verdict(StrEnum):
    DANGER = "DANGER"
    NOT_SURE = "NOT_SURE"
    NOTHING_BAD_FOUND = "NOTHING_BAD_FOUND"


def decide(results: Iterable[CheckResult]) -> Verdict:
    """Proof means Danger. Two strong signals from different checks mean Danger.

    Any weaker signal, any failed check, or no checks at all means Not sure.
    There is deliberately no "safe" outcome.
    """
    results = list(results)
    found = [e for r in results for e in r.evidence]
    strong_checks = {e.check for e in found if e.strength is Strength.STRONG}
    if any(e.strength is Strength.PROOF for e in found) or len(strong_checks) >= 2:
        return Verdict.DANGER
    if found or not results or not all(r.completed for r in results):
        return Verdict.NOT_SURE
    return Verdict.NOTHING_BAD_FOUND


def deciding_evidence(results: Iterable[CheckResult]) -> list[str]:
    """Reasons to show the user, strongest first. Danger always comes with evidence."""
    order = {Strength.PROOF: 0, Strength.STRONG: 1, Strength.CLUE: 2}
    found = sorted((e for r in results for e in r.evidence), key=lambda e: order[e.strength])
    seen: set[str] = set()
    reasons: list[str] = []
    for e in found:
        if e.reason not in seen:
            seen.add(e.reason)
            reasons.append(e.reason)
    return reasons
