"""In-process implementation of every memory port. Used by tests and by local single-process runs."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any


class InMemoryStore:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.RLock()
        self._items: dict[str, tuple[dict[str, Any], float]] = {}

    # -- helpers --------------------------------------------------------------------------

    def _get(self, key: str) -> dict[str, Any] | None:
        entry = self._items.get(key)
        if entry is None:
            return None
        value, expires = entry
        if expires and expires <= self._clock():
            del self._items[key]
            return None
        return value

    def _put(self, key: str, value: dict[str, Any], ttl: float) -> None:
        self._items[key] = (value, self._clock() + ttl if ttl else 0.0)

    # -- ResultCache ----------------------------------------------------------------------

    def find(self, fingerprint: str) -> dict[str, Any] | None:
        with self._lock:
            found = self._get(f"ITEM#{fingerprint}|RESULT")
            return dict(found) if found else None

    def save(self, fingerprint: str, result: dict[str, Any], ttl_seconds: int) -> None:
        with self._lock:
            self._put(f"ITEM#{fingerprint}|RESULT", dict(result), ttl_seconds)

    def claim(self, fingerprint: str, job_id: str, ttl_seconds: int) -> str | None:
        with self._lock:
            key = f"ITEM#{fingerprint}|LOCK"
            current = self._get(key)
            if current is not None:
                return str(current["job_id"])
            self._put(key, {"job_id": job_id}, ttl_seconds)
            return None

    def release(self, fingerprint: str, job_id: str) -> None:
        with self._lock:
            key = f"ITEM#{fingerprint}|LOCK"
            current = self._get(key)
            if current is not None and current.get("job_id") == job_id:
                del self._items[key]

    # -- JobStore -------------------------------------------------------------------------

    def create_job(self, job_id: str, meta: dict[str, Any], ttl_seconds: int) -> None:
        with self._lock:
            self._put(f"JOB#{job_id}|META", dict(meta), ttl_seconds)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            found = self._get(f"JOB#{job_id}|META")
            return dict(found) if found else None

    def update_job(self, job_id: str, fields: dict[str, Any]) -> None:
        with self._lock:
            key = f"JOB#{job_id}|META"
            entry = self._items.get(key)
            if entry is None:
                raise LookupError(job_id)
            entry[0].update(fields)

    def add_waiter(self, job_id: str, chat_ref: str) -> None:
        with self._lock:
            key = f"JOB#{job_id}|WAITERS"
            current = self._get(key) or {"refs": []}
            if chat_ref not in current["refs"]:
                current["refs"].append(chat_ref)
            self._put(key, current, 7 * 86400)

    def waiters(self, job_id: str) -> list[str]:
        with self._lock:
            found = self._get(f"JOB#{job_id}|WAITERS")
            return list(found["refs"]) if found else []

    def save_evidence(self, job_id: str, result: dict[str, Any], ttl_seconds: int) -> None:
        with self._lock:
            self._put(f"JOB#{job_id}|EVIDENCE#{result['check']}", dict(result), ttl_seconds)

    def evidence(self, job_id: str) -> list[dict[str, Any]]:
        with self._lock:
            prefix = f"JOB#{job_id}|EVIDENCE#"
            return [dict(v) for k, (v, _) in sorted(self._items.items()) if k.startswith(prefix)]

    # -- UserStore ------------------------------------------------------------------------

    def get_user(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            found = self._get(f"USER#{user_id}|PROFILE")
            return dict(found) if found else None

    def save_user(self, user_id: str, profile: dict[str, Any]) -> None:
        with self._lock:
            self._put(f"USER#{user_id}|PROFILE", dict(profile), 0)

    def delete_user(self, user_id: str) -> None:
        with self._lock:
            for key in [k for k in self._items if k.startswith(f"USER#{user_id}|")]:
                del self._items[key]

    # -- Dedup / RateLimiter --------------------------------------------------------------

    def first_time(self, key: str, ttl_seconds: int) -> bool:
        with self._lock:
            full = f"SEEN#{key}"
            if self._get(full) is not None:
                return False
            self._put(full, {}, ttl_seconds)
            return True

    def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        with self._lock:
            window = int(self._clock() // window_seconds)
            full = f"RATE#{key}#{window}"
            current = self._get(full) or {"n": 0}
            current["n"] += 1
            self._put(full, current, window_seconds)
            return bool(current["n"] <= limit)

    # -- NumberReports --------------------------------------------------------------------

    def report(self, number_fp: str, reporter_fp: str, ttl_seconds: int) -> int:
        with self._lock:
            full = f"NUMBER#{number_fp}|REPORTS"
            current = self._get(full) or {"reporters": []}
            if reporter_fp not in current["reporters"]:
                current["reporters"].append(reporter_fp)
            self._put(full, current, ttl_seconds)
            return len(current["reporters"])

    def count(self, number_fp: str) -> int:
        with self._lock:
            found = self._get(f"NUMBER#{number_fp}|REPORTS")
            return len(found["reporters"]) if found else 0

    # -- ApiKeys --------------------------------------------------------------------------

    def add_api_key(self, key_hash: str, client: dict[str, Any]) -> None:
        with self._lock:
            self._put(f"APIKEY#{key_hash}|CLIENT", dict(client), 0)

    def lookup(self, key_hash: str) -> dict[str, Any] | None:
        with self._lock:
            found = self._get(f"APIKEY#{key_hash}|CLIENT")
            return dict(found) if found else None

    # -- live calls / feedback ------------------------------------------------------------

    def get_call_state(self, connection_id: str) -> dict[str, Any] | None:
        with self._lock:
            found = self._get(f"CALL#{connection_id}|STATE")
            return dict(found) if found else None

    def save_call_state(self, connection_id: str, state: dict[str, Any], ttl_seconds: int) -> None:
        with self._lock:
            self._put(f"CALL#{connection_id}|STATE", dict(state), ttl_seconds)

    def delete_call_state(self, connection_id: str) -> None:
        with self._lock:
            self._items.pop(f"CALL#{connection_id}|STATE", None)

    def save_feedback(self, job_id: str, feedback: dict[str, Any], ttl_seconds: int) -> None:
        with self._lock:
            self._put(f"JOB#{job_id}|FEEDBACK#{int(self._clock() * 1000)}", dict(feedback), ttl_seconds)
