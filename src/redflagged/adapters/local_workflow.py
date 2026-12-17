"""Runs the manager in a background thread: the local stand-in for Step Functions."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence

from redflagged.application.manager import Manager
from redflagged.domain.evidence import CheckResult
from redflagged.domain.items import CheckName, Item

log = logging.getLogger(__name__)


class LocalWorkflow:
    def __init__(
        self,
        manager: Manager,
        on_done: Callable[[str, list[CheckResult]], object] | None = None,
        background: bool = True,
    ) -> None:
        self.manager = manager
        self.on_done = on_done
        self.background = background
        self._threads: list[threading.Thread] = []

    def start(self, job_id: str, item: Item, check_names: Sequence[str]) -> None:
        names = [CheckName(n) for n in check_names]
        if not self.background:
            self._run(job_id, item, names)
            return
        thread = threading.Thread(target=self._run, args=(job_id, item, names), name=job_id, daemon=True)
        self._threads = [t for t in self._threads if t.is_alive()]
        self._threads.append(thread)
        thread.start()

    def wait(self, timeout: float | None = None) -> None:
        for t in list(self._threads):
            t.join(timeout)

    def _run(self, job_id: str, item: Item, names: list[CheckName]) -> None:
        results = self.manager.run(item, names)
        if self.on_done is None:
            return
        try:
            self.on_done(job_id, results)
        except Exception:
            log.exception("finishing %s failed", job_id)
