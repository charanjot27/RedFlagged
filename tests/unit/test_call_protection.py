"""'Add Red Flagged to the call': codes, consent limits, warnings, and nothing but text kept."""

import json

import pytest

from redflagged.adapters.memory_store import InMemoryStore
from redflagged.application.call_guard import CallGuard
from redflagged.application.call_protection import (
    CODE_TTL,
    MAX_CALL_SECONDS,
    STARTS_PER_DEVICE_PER_HOUR,
    CallProtection,
    ProtectionError,
)


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def setup():
    clock = Clock()
    store = InMemoryStore(clock=clock)
    protection = CallProtection(store, CallGuard(), "+918000000000", b"s" * 32, clock=clock)
    return protection, store, clock


def test_ticket_gives_a_code_and_dial_string(setup):
    protection, _, _ = setup
    ticket = protection.start("dev_1")
    assert len(ticket.code) == 6 and ticket.code.isdigit()
    assert ticket.dial_uri == f"tel:+918000000000,,{ticket.code}%23"
    assert ticket.expires_in == CODE_TTL
    assert protection.alerts(ticket.session_id, ticket.watch_token)["status"] == "WAITING"


def test_code_works_once_and_only_in_time(setup):
    protection, _, clock = setup
    ticket = protection.start("dev_1")
    assert protection.redeem(ticket.code) == ticket.session_id
    assert protection.redeem(ticket.code) is None  # single use
    late = protection.start("dev_1")
    clock.now += CODE_TTL + 1
    assert protection.redeem(late.code) is None  # expired
    assert protection.redeem("12") is None and protection.redeem("abcdef") is None


def test_rate_limit_and_not_configured(setup):
    protection, store, clock = setup
    for _ in range(STARTS_PER_DEVICE_PER_HOUR):
        protection.start("dev_9")
    with pytest.raises(ProtectionError) as exc:
        protection.start("dev_9")
    assert exc.value.status == 429
    off = CallProtection(store, CallGuard(), "", b"s" * 32, clock=clock)
    with pytest.raises(ProtectionError) as exc:
        off.start("dev_1")
    assert exc.value.status == 503


def test_warnings_follow_the_call_guard(setup):
    protection, _, _ = setup
    ticket = protection.start("dev_1")
    sid = protection.redeem(ticket.code)
    assert protection.on_sentence(sid, "Remember, never share your OTP with anyone.") is None
    alert = protection.on_sentence(sid, "Sir please tell me the OTP you just received")
    assert alert["level"] == "WARN" and "OTP" in alert["reason"]
    seen = protection.alerts(sid, ticket.watch_token)
    assert seen["status"] == "ACTIVE" and [a["seq"] for a in seen["alerts"]] == [1]
    assert protection.alerts(sid, ticket.watch_token, since=1)["alerts"] == []


def test_watch_token_is_required(setup):
    protection, _, _ = setup
    ticket = protection.start("dev_1")
    for token in ("", "wrong", ticket.watch_token[:-1]):
        with pytest.raises(ProtectionError) as exc:
            protection.alerts(ticket.session_id, token)
        assert exc.value.status == 404


def test_calls_end_after_an_hour_and_drop_the_text(setup):
    protection, store, clock = setup
    ticket = protection.start("dev_1")
    sid = protection.redeem(ticket.code)
    protection.on_sentence(sid, "hello this is the bank calling")
    clock.now += MAX_CALL_SECONDS + 1
    assert protection.on_sentence(sid, "tell me the OTP") is None
    assert not protection.is_active(sid)
    saved = store.get_call_state(f"protect:{sid}")
    assert saved["status"] == "ENDED" and saved["guard"] == {}


def test_stream_token_only_for_active_sessions(setup):
    protection, _, _ = setup
    ticket = protection.start("dev_1")
    token = protection.stream_token(ticket.session_id)
    assert not protection.stream_allowed(ticket.session_id, token)  # not yet redeemed
    protection.redeem(ticket.code)
    assert protection.stream_allowed(ticket.session_id, token)
    assert not protection.stream_allowed(ticket.session_id, "0" * 64)


def test_only_text_is_kept(setup):
    protection, store, _ = setup
    ticket = protection.start("dev_1")
    sid = protection.redeem(ticket.code)
    protection.on_sentence(sid, "please send the OTP now")
    dumped = json.dumps(store.get_call_state(f"protect:{sid}"))
    assert "audio" not in dumped.lower() and "payload" not in dumped.lower()
    protection.end(sid)
    assert store.get_call_state(f"protect:{sid}")["guard"] == {}
