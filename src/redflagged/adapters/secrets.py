"""Secrets Manager JSON secrets, cached for the life of a warm Lambda (and refreshed hourly)."""

from __future__ import annotations

import json
import threading
import time
from typing import Any

_CACHE_SECONDS = 3600


class SecretCache:
    def __init__(self, client: Any) -> None:
        self.client = client
        self._lock = threading.Lock()
        self._values: dict[str, tuple[float, dict[str, str]]] = {}

    def get(self, arn: str) -> dict[str, str]:
        with self._lock:
            hit = self._values.get(arn)
            if hit and hit[0] > time.monotonic():
                return hit[1]
            raw = self.client.get_secret_value(SecretId=arn)["SecretString"]
            value = {str(k): str(v) for k, v in json.loads(raw).items()}
            self._values[arn] = (time.monotonic() + _CACHE_SECONDS, value)
            return value
