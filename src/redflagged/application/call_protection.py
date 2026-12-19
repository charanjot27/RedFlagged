"""'Add Red Flagged to the call': the user adds our number to a call they are on, and we warn them.

Phones do not let apps hear calls, so the user adds Red Flagged as a third party (a normal conference
call) after tapping "Protect this call". Consent comes first:

* the user asks for protection (a one-time 6-digit code, valid 10 minutes, single use);
* everyone on the call hears that it is being checked for fraud and that audio is not recorded;
* a protected call ends after 60 minutes.

We keep only what CallGuard keeps (the text of the last 30 seconds) and the warnings (text only).
Audio never reaches this module and is never stored.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from redflagged.application.call_guard import CallGuard
from redflagged.application.ports import CallStates, Dedup, RateLimiter

CODE_TTL = 600
SESSION_TTL = 2 * 3600
MAX_CALL_SECONDS = 3600
MAX_ALERTS = 50
STARTS_PER_DEVICE_PER_HOUR = 6


class ProtectionError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class _Store(CallStates, Dedup, RateLimiter):
    """The memory ports this use case needs (any Store adapter has them)."""


@dataclass(frozen=True)
class Ticket:
    session_id: str
    code: str
    join_number: str
    expires_in: int
    watch_token: str

    @property
    def dial_uri(self) -> str:
        # Two pauses let the call connect before the code is sent as key presses; '#' ends it.
        return f"tel:{self.join_number},,{self.code}%23"

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "code": self.code,
            "join_number": self.join_number,
            "expires_in": self.expires_in,
            "watch_token": self.watch_token,
            "dial": self.dial_uri,
        }


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class CallProtection:
    store: _Store
    guard: CallGuard
    join_number: str
    secret: bytes
    clock: Callable[[], float] = time.time
    _code: Callable[[], str] = field(default=lambda: f"{secrets.randbelow(10**6):06d}", repr=False)

    # -- the app ----------------------------------------------------------------------------

    def start(self, client_id: str) -> Ticket:
        if not self.join_number:
            raise ProtectionError(503, "call protection is not set up on this server")
        if not self.store.allow(f"protect:{client_id}", STARTS_PER_DEVICE_PER_HOUR, 3600):
            raise ProtectionError(429, "too many protected calls; try again later")
        session_id = "call_" + secrets.token_hex(12)
        watch_token = secrets.token_urlsafe(24)
        for _ in range(20):
            code = self._code()
            if self.store.get_call_state(f"protect-code:{code}") is None:
                break
        else:
            raise ProtectionError(503, "no free code right now; try again")
        now = self.clock()
        self.store.save_call_state(
            f"protect-code:{code}", {"session_id": session_id, "expires_at": now + CODE_TTL}, CODE_TTL
        )
        self._save(
            session_id,
            {
                "client_id": client_id,
                "watch": _hash(watch_token),
                "status": "WAITING",
                "created_at": now,
                "alerts": [],
                "seq": 0,
                "guard": {},
            },
        )
        return Ticket(session_id, code, self.join_number, CODE_TTL, watch_token)

    def alerts(self, session_id: str, watch_token: str, since: int = 0) -> dict[str, Any]:
        session = self._load(session_id)
        if session is None or not hmac.compare_digest(session["watch"], _hash(watch_token or "")):
            raise ProtectionError(404, "not found")
        self._expire_if_too_long(session_id, session)
        return {
            "status": session["status"],
            "alerts": [a for a in session["alerts"] if int(a["seq"]) > since],
            "next": session["seq"],
        }

    # -- the phone line -----------------------------------------------------------------------

    def redeem(self, code: str) -> str | None:
        """The code typed on our line. Valid once, within 10 minutes. Returns the session id."""
        code = "".join(ch for ch in code if ch.isdigit())
        if len(code) != 6:
            return None
        entry = self.store.get_call_state(f"protect-code:{code}")
        if entry is None or float(entry["expires_at"]) < self.clock():
            return None
        if not self.store.first_time(f"protect-redeem:{code}", CODE_TTL):
            return None  # someone used it already
        self.store.delete_call_state(f"protect-code:{code}")
        session_id = str(entry["session_id"])
        session = self._load(session_id)
        if session is None or session["status"] != "WAITING":
            return None
        session.update(status="ACTIVE", started_at=self.clock())
        self._save(session_id, session)
        return session_id

    def stream_token(self, session_id: str) -> str:
        """Proves an audio stream was opened from our own TwiML, not by a stranger."""
        return hmac.new(self.secret, f"stream|{session_id}".encode(), hashlib.sha256).hexdigest()

    def stream_allowed(self, session_id: str, token: str) -> bool:
        session = self._load(session_id)
        return (
            session is not None
            and session["status"] == "ACTIVE"
            and hmac.compare_digest(self.stream_token(session_id), token or "")
        )

    def on_sentence(self, session_id: str, sentence: str) -> dict[str, Any] | None:
        """One finished sentence heard on the call. Returns the new warning, if any."""
        session = self._load(session_id)
        if session is None or session["status"] != "ACTIVE":
            return None
        if self._expire_if_too_long(session_id, session):
            return None
        now = self.clock()
        state, alert = self.guard.on_sentence(session.get("guard") or {}, sentence, now)
        session["guard"] = state
        new = None
        if alert.level != "OK":
            session["seq"] = int(session["seq"]) + 1
            new = {"seq": session["seq"], "level": alert.level, "reason": alert.reason, "at": now}
            session["alerts"] = (session["alerts"] + [new])[-MAX_ALERTS:]
        self._save(session_id, session)
        return new

    def end(self, session_id: str) -> None:
        session = self._load(session_id)
        if session is None:
            return
        session.update(status="ENDED", guard={})  # drop the text window as soon as the call ends
        self._save(session_id, session)

    def is_active(self, session_id: str) -> bool:
        session = self._load(session_id)
        return session is not None and session["status"] == "ACTIVE" and not self._too_long(session)

    # -- helpers ----------------------------------------------------------------------------

    def _too_long(self, session: dict[str, Any]) -> bool:
        started = session.get("started_at")
        return started is not None and self.clock() - float(started) > MAX_CALL_SECONDS

    def _expire_if_too_long(self, session_id: str, session: dict[str, Any]) -> bool:
        if session["status"] == "ACTIVE" and self._too_long(session):
            session.update(status="ENDED", guard={})
            self._save(session_id, session)
            return True
        return False

    def _load(self, session_id: str) -> dict[str, Any] | None:
        if not session_id.startswith("call_"):
            return None
        return self.store.get_call_state(f"protect:{session_id}")

    def _save(self, session_id: str, session: dict[str, Any]) -> None:
        self.store.save_call_state(f"protect:{session_id}", session, SESSION_TTL)
