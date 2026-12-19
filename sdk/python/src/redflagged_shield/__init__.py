"""Red Flagged Shield: add one line, see what your app is about to leak.

    import redflagged_shield
    redflagged_shield.protect()              # warn on stderr
    redflagged_shield.protect(mode="block")  # refuse to send

Nothing your app sends ever leaves your machine because of Shield: requests are inspected in your own
process. With ``check_destinations=True`` only the destination's address (scheme and host) is sent to
Red Flagged to ask whether it is dangerous.
"""

from __future__ import annotations

import contextlib
import os
from typing import Any, Callable, Optional, TypeVar

from .detectors import Finding, scan_text
from .guard import DataLeakBlocked, LeakEvent, Protection, active, covered_libraries, protect

__version__ = "0.1.0"
__all__ = [
    "DataLeakBlocked",
    "Finding",
    "LeakEvent",
    "Protection",
    "active",
    "covered_libraries",
    "protect",
    "protect_from_env",
    "protected",
    "scan_text",
]

F = TypeVar("F", bound=Callable[..., Any])


class protected(contextlib.ContextDecorator):
    """``with protected(): ...`` or ``@protected(mode="block")``: on inside, off after."""

    def __init__(self, **options: Any) -> None:
        self.options = options
        self._protection: Optional[Protection] = None

    def __enter__(self) -> Protection:
        self._protection = protect(**self.options)
        return self._protection

    def __exit__(self, *exc: Any) -> None:
        if self._protection is not None:
            self._protection.stop()


def protect_from_env() -> Optional[Protection]:
    """Turns Shield on from environment variables. Does nothing if REDFLAGGED_SHIELD is unset or off.

    REDFLAGGED_SHIELD=warn|block|log, REDFLAGGED_SHIELD_ALLOW=host1,host2,
    REDFLAGGED_SHIELD_DESTINATIONS=1 (check destinations), REDFLAGGED_SERVER=http://...
    """
    mode = os.environ.get("REDFLAGGED_SHIELD", "").strip().lower()
    if mode in ("", "0", "off", "false", "no"):
        return None
    if mode in ("1", "on", "true", "yes"):
        mode = "warn"
    allow = [h.strip() for h in os.environ.get("REDFLAGGED_SHIELD_ALLOW", "").split(",") if h.strip()]
    destinations = os.environ.get("REDFLAGGED_SHIELD_DESTINATIONS", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    return protect(mode=mode, allow_hosts=allow, check_destinations=destinations)
