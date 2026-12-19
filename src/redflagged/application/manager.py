"""Component 12, local form: run only the needed checks, in parallel, each with a time limit,
two retries for temporary faults, and a catch that returns ``completed: false``.

On AWS the same contract is enforced by Step Functions (infra/statemachine.asl.json).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field

from redflagged.application.checks.base import Check
from redflagged.application.ports import TransientError
from redflagged.domain.evidence import CheckResult
from redflagged.domain.items import CheckName, Item

log = logging.getLogger(__name__)

DEFAULT_TIMEOUTS: dict[CheckName, float] = {
    CheckName.MESSAGE: 15,
    CheckName.NEWS: 30,
    CheckName.LINK_DOMAIN: 15,
    CheckName.LINK: 120,
    CheckName.APP_PERMISSIONS: 60,
    CheckName.APP_DISGUISE: 10,
    CheckName.CHEAPFAKE: 30,
    CheckName.MORPH: 30,
    CheckName.DEEPFAKE: 120,
    CheckName.TOOL: 180,
    CheckName.TOOL_TEXT: 30,
    CheckName.CELEB_ENDORSEMENT: 30,
    CheckName.MALWARE_SCAN: 75,
}


@dataclass
class Manager:
    checks: Mapping[CheckName, Check]
    timeouts: Mapping[CheckName, float] = field(default_factory=lambda: dict(DEFAULT_TIMEOUTS))
    retries: int = 2
    retry_backoff_seconds: float = 0.5
    max_workers: int = 8

    def run(self, item: Item, names: Sequence[CheckName]) -> list[CheckResult]:
        if not names:
            return []
        pool = ThreadPoolExecutor(max_workers=min(self.max_workers, len(names)), thread_name_prefix="check")
        try:
            futures: dict[CheckName, Future[CheckResult]] = {
                name: pool.submit(self._run_one, name, item) for name in names
            }
            deadline = time.monotonic() + max(self._budget(n) for n in names)
            results = []
            for name, fut in futures.items():
                wait = max(0.0, min(self._budget(name), deadline - time.monotonic()))
                try:
                    results.append(fut.result(timeout=wait))
                except FutureTimeout:
                    log.warning("check timed out: %s", name.value)
                    results.append(CheckResult.failed(name.value, "time limit reached"))
        finally:
            # A stuck check cannot keep us waiting: do not join its thread.
            pool.shutdown(wait=False, cancel_futures=True)
        return results

    def _budget(self, name: CheckName) -> float:
        per_try = self.timeouts.get(name, 60)
        return per_try * (self.retries + 1) + self.retry_backoff_seconds * 4

    def _run_one(self, name: CheckName, item: Item) -> CheckResult:
        check = self.checks.get(name)
        if check is None:
            return CheckResult.failed(name.value, "check is not configured")
        attempt = 0
        start = time.monotonic()
        while True:
            try:
                result = check.run(item)
                if result.check != name.value:
                    return CheckResult.failed(name.value, f"check returned {result.check!r}")
                return result
            except TransientError as exc:
                if attempt >= self.retries:
                    return CheckResult.failed(name.value, f"temporary fault: {exc}", self._ms(start))
                attempt += 1
                time.sleep(self.retry_backoff_seconds * (2 ** (attempt - 1)))
            except Exception as exc:
                log.exception("check crashed: %s", name.value)
                return CheckResult.failed(name.value, f"{type(exc).__name__}: {exc}", self._ms(start))

    @staticmethod
    def _ms(start: float) -> int:
        return int((time.monotonic() - start) * 1000)
