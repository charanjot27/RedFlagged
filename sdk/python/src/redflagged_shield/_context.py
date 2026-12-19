"""Marks Red Flagged's own network calls so the guard never inspects or blocks itself."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

_local = threading.local()


def is_internal() -> bool:
    return bool(getattr(_local, "depth", 0))


@contextmanager
def internal() -> Iterator[None]:
    _local.depth = getattr(_local, "depth", 0) + 1
    try:
        yield
    finally:
        _local.depth -= 1
