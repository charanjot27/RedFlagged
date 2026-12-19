"""GET /v1/health: is Red Flagged working? Cheap probes, short time limits, no secrets in the answer.

Each part is "ok", "off" (not set up, which is allowed) or "error". The whole service is "ok" when its
memory and file storage answer; otherwise "degraded" (checks would only give "Not sure").
"""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any

from redflagged import __version__
from redflagged.domain.items import CheckName

PROBE_SECONDS = 2.0
CORE = ("store", "blobs")

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="health")


def _probe(fn: Callable[[], object]) -> str:
    future = _pool.submit(fn)
    try:
        future.result(timeout=PROBE_SECONDS)
    except FutureTimeout:
        return "error"
    except Exception:
        return "error"
    return "ok"


def _on(value: object) -> str:
    return "ok" if value is not None else "off"


def health(app: Any) -> dict[str, Any]:
    news = app.checks.get(CheckName.NEWS)
    service = app.service
    checks = {
        # A read of a key that never exists: proves the database answers, writes nothing.
        "store": _probe(lambda: app.store.get_job("health-probe")),
        # Signing a link needs no network call: proves storage is configured.
        "blobs": _probe(lambda: app.blobs.presign_get("health/probe", 60)),
        "sandbox": "ok" if CheckName.LINK in app.checks else "off",
        "factcheck": _on(getattr(news, "search", None)),
        "ocr": _on(getattr(service, "screenshot_reader", None)),
        "ai": _on(getattr(getattr(service, "reply", None), "explainer", None)),
    }
    status = "ok" if all(checks[name] == "ok" for name in CORE) else "degraded"
    return {"status": status, "version": __version__, "time": int(time.time()), "checks": checks}
