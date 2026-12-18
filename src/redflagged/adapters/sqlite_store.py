"""Every memory port in one SQLite file, for local runs that should survive a restart."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory (
    pk TEXT NOT NULL,
    sk TEXT NOT NULL,
    data TEXT NOT NULL,
    expires_at REAL,
    PRIMARY KEY (pk, sk)
);
CREATE INDEX IF NOT EXISTS memory_expiry ON memory (expires_at);
"""


class SqliteStore:
    def __init__(self, path: str | Path, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.RLock()
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # -- helpers --------------------------------------------------------------------------

    def _get(self, pk: str, sk: str) -> dict[str, Any] | None:
        row = self._db.execute(
            "SELECT data FROM memory WHERE pk = ? AND sk = ? AND (expires_at IS NULL OR expires_at > ?)",
            (pk, sk, self._clock()),
        ).fetchone()
        if row is None:
            return None
        data: dict[str, Any] = json.loads(row[0])
        return data

    def _put(self, pk: str, sk: str, data: dict[str, Any], ttl: float = 0) -> None:
        expires = self._clock() + ttl if ttl else None
        self._db.execute(
            "INSERT OR REPLACE INTO memory (pk, sk, data, expires_at) VALUES (?, ?, ?, ?)",
            (pk, sk, json.dumps(data), expires),
        )

    def _delete(self, pk: str, sk: str) -> None:
        self._db.execute("DELETE FROM memory WHERE pk = ? AND sk = ?", (pk, sk))

    def purge_expired(self) -> int:
        with self._lock:
            cur = self._db.execute(
                "DELETE FROM memory WHERE expires_at IS NOT NULL AND expires_at <= ?", (self._clock(),)
            )
            return cur.rowcount

    # -- ResultCache ----------------------------------------------------------------------

    def find(self, fingerprint: str) -> dict[str, Any] | None:
        with self._lock:
            return self._get(f"ITEM#{fingerprint}", "RESULT")

    def save(self, fingerprint: str, result: dict[str, Any], ttl_seconds: int) -> None:
        with self._lock:
            self._put(f"ITEM#{fingerprint}", "RESULT", result, ttl_seconds)

    def claim(self, fingerprint: str, job_id: str, ttl_seconds: int) -> str | None:
        with self._lock:
            current = self._get(f"ITEM#{fingerprint}", "LOCK")
            if current is not None:
                return str(current["job_id"])
            self._put(f"ITEM#{fingerprint}", "LOCK", {"job_id": job_id}, ttl_seconds)
            return None

    def release(self, fingerprint: str, job_id: str) -> None:
        with self._lock:
            current = self._get(f"ITEM#{fingerprint}", "LOCK")
            if current is not None and current.get("job_id") == job_id:
                self._delete(f"ITEM#{fingerprint}", "LOCK")

    # -- JobStore -------------------------------------------------------------------------

    def create_job(self, job_id: str, meta: dict[str, Any], ttl_seconds: int) -> None:
        with self._lock:
            self._put(f"JOB#{job_id}", "META", meta, ttl_seconds)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._get(f"JOB#{job_id}", "META")

    def update_job(self, job_id: str, fields: dict[str, Any]) -> None:
        with self._lock:
            row = self._db.execute(
                "SELECT data, expires_at FROM memory WHERE pk = ? AND sk = 'META'", (f"JOB#{job_id}",)
            ).fetchone()
            if row is None:
                raise LookupError(job_id)
            data = json.loads(row[0])
            data.update(fields)
            self._db.execute(
                "UPDATE memory SET data = ? WHERE pk = ? AND sk = 'META'", (json.dumps(data), f"JOB#{job_id}")
            )

    def add_waiter(self, job_id: str, chat_ref: str) -> None:
        with self._lock:
            current = self._get(f"JOB#{job_id}", "WAITERS") or {"refs": []}
            if chat_ref not in current["refs"]:
                current["refs"].append(chat_ref)
            self._put(f"JOB#{job_id}", "WAITERS", current, 7 * 86400)

    def waiters(self, job_id: str) -> list[str]:
        with self._lock:
            found = self._get(f"JOB#{job_id}", "WAITERS")
            return list(found["refs"]) if found else []

    def save_evidence(self, job_id: str, result: dict[str, Any], ttl_seconds: int) -> None:
        with self._lock:
            self._put(f"JOB#{job_id}", f"EVIDENCE#{result['check']}", result, ttl_seconds)

    def evidence(self, job_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT data FROM memory WHERE pk = ? AND sk LIKE 'EVIDENCE#%' "
                "AND (expires_at IS NULL OR expires_at > ?) ORDER BY sk",
                (f"JOB#{job_id}", self._clock()),
            ).fetchall()
            return [json.loads(r[0]) for r in rows]

    # -- UserStore ------------------------------------------------------------------------

    def get_user(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._get(f"USER#{user_id}", "PROFILE")

    def save_user(self, user_id: str, profile: dict[str, Any]) -> None:
        with self._lock:
            self._put(f"USER#{user_id}", "PROFILE", profile)

    def delete_user(self, user_id: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM memory WHERE pk = ?", (f"USER#{user_id}",))

    # -- Dedup / RateLimiter --------------------------------------------------------------

    def first_time(self, key: str, ttl_seconds: int) -> bool:
        with self._lock:
            if self._get(f"UPDATE#{key}", "SEEN") is not None:
                return False
            self._put(f"UPDATE#{key}", "SEEN", {}, ttl_seconds)
            return True

    def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        with self._lock:
            window = int(self._clock() // window_seconds)
            pk = f"RATE#{key}#{window}"
            current = self._get(pk, "COUNT") or {"n": 0}
            current["n"] += 1
            self._put(pk, "COUNT", current, window_seconds + 60)
            return bool(current["n"] <= limit)

    # -- NumberReports --------------------------------------------------------------------

    def report(self, number_fp: str, reporter_fp: str, ttl_seconds: int) -> int:
        with self._lock:
            current = self._get(f"NUMBER#{number_fp}", "REPORTS") or {"reporters": []}
            if reporter_fp not in current["reporters"]:
                current["reporters"].append(reporter_fp)
            self._put(f"NUMBER#{number_fp}", "REPORTS", current, ttl_seconds)
            return len(current["reporters"])

    def count(self, number_fp: str) -> int:
        with self._lock:
            found = self._get(f"NUMBER#{number_fp}", "REPORTS")
            return len(found["reporters"]) if found else 0

    # -- ApiKeys --------------------------------------------------------------------------

    def add_api_key(self, key_hash: str, client: dict[str, Any]) -> None:
        with self._lock:
            self._put(f"APIKEY#{key_hash}", "CLIENT", client)

    def lookup(self, key_hash: str) -> dict[str, Any] | None:
        with self._lock:
            return self._get(f"APIKEY#{key_hash}", "CLIENT")

    # -- live calls / feedback ------------------------------------------------------------

    def get_call_state(self, connection_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._get(f"CALL#{connection_id}", "STATE")

    def save_call_state(self, connection_id: str, state: dict[str, Any], ttl_seconds: int) -> None:
        with self._lock:
            self._put(f"CALL#{connection_id}", "STATE", state, ttl_seconds)

    def delete_call_state(self, connection_id: str) -> None:
        with self._lock:
            self._delete(f"CALL#{connection_id}", "STATE")

    def save_feedback(self, job_id: str, feedback: dict[str, Any], ttl_seconds: int) -> None:
        with self._lock:
            self._put(f"JOB#{job_id}", f"FEEDBACK#{int(self._clock() * 1000)}", feedback, ttl_seconds)
