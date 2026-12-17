"""The contract every check follows."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol

from redflagged.domain.evidence import CheckResult
from redflagged.domain.items import CheckName, Item


class Check(Protocol):
    name: CheckName

    def run(self, item: Item) -> CheckResult: ...


def timed(name: CheckName, fn: Callable[[], CheckResult]) -> CheckResult:
    """Run ``fn`` and stamp the duration. Unexpected errors become a failed check (Not sure)."""
    start = time.monotonic()
    result = fn()
    ms = int((time.monotonic() - start) * 1000)
    return CheckResult(
        check=result.check or name.value,
        completed=result.completed,
        evidence=result.evidence,
        video_key=result.video_key,
        artifacts=result.artifacts,
        duration_ms=ms,
        error=result.error,
    )
