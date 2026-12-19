"""The phone line end to end, with a fake speech service: webhook -> code -> audio -> warnings."""

import asyncio
import base64
import json

import pytest

aiohttp = pytest.importorskip("aiohttp")
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

from redflagged.adapters.memory_store import InMemoryStore  # noqa: E402
from redflagged.adapters.twilio import ANNOUNCE_EN, signature  # noqa: E402
from redflagged.application.call_guard import CallGuard  # noqa: E402
from redflagged.application.call_protection import CallProtection  # noqa: E402
from redflagged.entrypoints.telephony_server import make_app  # noqa: E402

TOKEN = "twilio-test-token"
PUBLIC = "https://calls.example"
WSS = "wss://calls.example/telephony/stream"


class FakeStream:
    """Turns each audio frame into the next scripted sentence (a stand-in for Transcribe)."""

    def __init__(self, script):
        self.script = list(script)
        self.audio_bytes = 0
        self.queue = asyncio.Queue()

    async def send_audio(self, pcm16):
        self.audio_bytes += len(pcm16)
        if self.script:
            await self.queue.put(self.script.pop(0))

    async def finish(self):
        await self.queue.put(None)

    async def sentences(self):
        while (s := await self.queue.get()) is not None:
            yield s


class FakeSpeech:
    def __init__(self, script):
        self.script = script
        self.streams = []

    async def open(self, sample_rate, language):
        assert sample_rate == 8000
        stream = FakeStream(self.script)
        self.streams.append(stream)
        return stream


def signed(path, params):
    return {"X-Twilio-Signature": signature(TOKEN, PUBLIC + path, params.items())}


async def scenario(script, tamper_token=False):
    store = InMemoryStore()
    protection = CallProtection(store, CallGuard(), "+918000000000", b"k" * 32)
    speech = FakeSpeech(script)
    app = make_app(protection, speech, lambda: TOKEN, PUBLIC, WSS)
    async with TestClient(TestServer(app)) as client:
        ticket = protection.start("dev_1")

        voice = {"CallSid": "CA1", "From": "+919999999999"}
        resp = await client.post(
            "/v1/telephony/twilio/voice", data=voice, headers=signed("/v1/telephony/twilio/voice", voice)
        )
        assert resp.status == 200 and "<Gather" in await resp.text()

        code = {"CallSid": "CA1", "Digits": ticket.code}
        resp = await client.post(
            "/v1/telephony/twilio/code", data=code, headers=signed("/v1/telephony/twilio/code", code)
        )
        twiml = await resp.text()
        assert ANNOUNCE_EN in twiml and WSS in twiml
        stream_token = twiml.split('name="token" value="')[1].split('"')[0]

        ws = await client.ws_connect("/telephony/stream")
        start = {"session": ticket.session_id, "token": "bad" if tamper_token else stream_token}
        await ws.send_str(json.dumps({"event": "start", "start": {"customParameters": start}}))
        frame = base64.b64encode(b"\xff" * 160).decode()
        for _ in range(len(script)):
            await ws.send_str(json.dumps({"event": "media", "media": {"payload": frame}}))
        await ws.send_str(json.dumps({"event": "stop"}))
        await ws.receive(timeout=5)  # the server closes after stop
        await ws.close()
        for _ in range(50):
            if protection.alerts(ticket.session_id, ticket.watch_token)["status"] != "ACTIVE":
                break
            await asyncio.sleep(0.02)

        status = {"CallSid": "CA1", "CallStatus": "completed"}
        resp = await client.post(
            "/v1/telephony/twilio/status", data=status, headers=signed("/v1/telephony/twilio/status", status)
        )
        assert resp.status == 204
        return protection.alerts(ticket.session_id, ticket.watch_token), speech, store


def test_scam_call_raises_a_warning():
    script = [
        "Hello, I am calling from your bank.",
        "Never share your OTP is what they say.",
        "Now tell me the OTP you received.",
    ]
    alerts, speech, store = asyncio.run(scenario(script))
    assert alerts["status"] == "ENDED"
    warns = [a for a in alerts["alerts"] if a["level"] == "WARN"]
    assert len(warns) == 1 and "OTP" in warns[0]["reason"]
    assert speech.streams[0].audio_bytes == 3 * 320  # 160 mu-law bytes -> 320 bytes of PCM per frame
    dump = json.dumps(store._items, default=str)
    assert "//8" not in dump and "payload" not in dump  # no audio stored anywhere


def test_stream_with_wrong_token_is_refused():
    alerts, speech, _ = asyncio.run(scenario(["tell me the OTP"], tamper_token=True))
    assert speech.streams == []
    assert alerts["alerts"] == []


def test_unsigned_webhooks_are_refused():
    async def run():
        protection = CallProtection(InMemoryStore(), CallGuard(), "+918000000000", b"k" * 32)
        app = make_app(protection, FakeSpeech([]), lambda: TOKEN, PUBLIC, WSS)
        async with TestClient(TestServer(app)) as client:
            ticket = protection.start("dev_1")
            data = {"CallSid": "CA1", "Digits": ticket.code}
            resp = await client.post("/v1/telephony/twilio/code", data=data)
            assert resp.status == 403
            resp = await client.post(
                "/v1/telephony/twilio/code", data=data, headers={"X-Twilio-Signature": "AAAA"}
            )
            assert resp.status == 403
            assert protection.redeem(ticket.code) == ticket.session_id  # the code was not used up
            assert (await client.get("/healthz")).status == 200

    asyncio.run(run())
