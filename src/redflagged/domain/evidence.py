"""Evidence and check results: what every check returns. Checks never return a verdict."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

SCHEMA_VERSION = 1


class Strength(StrEnum):
    PROOF = "PROOF"  # we watched it do something harmful
    STRONG = "STRONG"  # a tested signal, above its threshold
    CLUE = "CLUE"  # weak: can never decide alone


@dataclass(frozen=True)
class Evidence:
    """One finding. ``check`` is the independent signal source that produced it."""

    check: str
    strength: Strength
    reason: str
    details: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"strength": self.strength.value, "reason": self.reason}
        if self.details:
            out["details"] = dict(self.details)
        return out


@dataclass(frozen=True)
class CheckResult:
    """The agreed result shape (see docs/contract.md). ``completed=False`` means the check failed."""

    check: str
    completed: bool
    evidence: tuple[Evidence, ...] = ()
    video_key: str | None = None
    artifacts: Mapping[str, str] = field(default_factory=dict)
    duration_ms: int = 0
    error: str | None = None

    def __post_init__(self) -> None:
        for e in self.evidence:
            if e.check != self.check:
                raise ValueError(f"evidence from {e.check!r} inside result of {self.check!r}")
        if not self.completed and self.evidence:
            # A failed check may still report what it saw before failing, but only as clues.
            if any(e.strength is not Strength.CLUE for e in self.evidence):
                raise ValueError("a check that did not complete may only report CLUE evidence")

    @classmethod
    def failed(cls, check: str, error: str, duration_ms: int = 0) -> CheckResult:
        return cls(check=check, completed=False, error=error[:500], duration_ms=duration_ms)

    def to_dict(self, job_id: str = "") -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "job_id": job_id,
            "check": self.check,
            "completed": self.completed,
            "evidence": [e.to_dict() for e in self.evidence],
            "video_key": self.video_key,
            "duration_ms": self.duration_ms,
        }
        if self.artifacts:
            out["artifacts"] = dict(self.artifacts)
        if self.error:
            out["error"] = self.error
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CheckResult:
        """Parse untrusted JSON. Anything malformed becomes a failed check, never a clean result."""
        check = str(data.get("check") or "unknown")
        try:
            if int(data.get("schema_version", 0)) != SCHEMA_VERSION:
                return cls.failed(check, "unsupported schema_version")
            raw = data.get("evidence") or []
            if not isinstance(raw, list):
                return cls.failed(check, "evidence is not a list")
            evidence = tuple(
                Evidence(
                    check=check,
                    strength=Strength(str(item["strength"])),
                    reason=str(item["reason"])[:500],
                    details=dict(item.get("details") or {}),
                )
                for item in raw
            )
            completed = data.get("completed") is True
            if not completed:
                evidence = tuple(e for e in evidence if e.strength is Strength.CLUE)
            artifacts = data.get("artifacts") or {}
            return cls(
                check=check,
                completed=completed,
                evidence=evidence,
                video_key=str(data["video_key"]) if data.get("video_key") else None,
                artifacts={str(k): str(v) for k, v in dict(artifacts).items()},
                duration_ms=int(data.get("duration_ms") or 0),
                error=str(data["error"])[:500] if data.get("error") else None,
            )
        except (KeyError, TypeError, ValueError) as exc:
            return cls.failed(check, f"malformed result: {exc}")
