import base64
import struct

from redflagged.adapters.twilio import (
    ANNOUNCE_EN,
    TwilioLine,
    signature,
    stream_event,
    ulaw_to_pcm16,
    valid_request,
)

# Twilio's documented example (request validation).
URL = "https://mycompany.com/myapp.php?foo=1&bar=2"
PARAMS = {
    "CallSid": "CA1234567890ABCDE",
    "Caller": "+12349013030",
    "Digits": "1234",
    "From": "+12349013030",
    "To": "+18005551212",
}


def test_signature_matches_twilios_example():
    assert signature("12345", URL, PARAMS.items()) == "0/KCTR6DLpKmkAf8muzZqo1nDgQ="
    assert valid_request("12345", URL, PARAMS.items(), "0/KCTR6DLpKmkAf8muzZqo1nDgQ=")


def test_wrong_or_missing_signature_is_rejected():
    assert not valid_request("12345", URL, PARAMS.items(), "AAAA")
    assert not valid_request("12345", URL, PARAMS.items(), None)
    assert not valid_request("", URL, PARAMS.items(), "0/KCTR6DLpKmkAf8muzZqo1nDgQ=")
    tampered = {**PARAMS, "Digits": "9999"}
    assert not valid_request("12345", URL, tampered.items(), "0/KCTR6DLpKmkAf8muzZqo1nDgQ=")


def test_twiml_asks_for_the_code_then_announces_before_streaming():
    line = TwilioLine()
    ask = line.ask_for_code("https://calls.example/v1/telephony/twilio/code")
    assert '<Gather input="dtmf" numDigits="6"' in ask and 'finishOnKey="#"' in ask
    body = line.protect("wss://calls.example/telephony/stream", "call_ab", "tok&<x>", 3600)
    assert body.index("<Start><Stream") < body.index(ANNOUNCE_EN)
    assert body.count(ANNOUNCE_EN) == 3  # heard again after the user taps Merge
    assert 'value="tok&amp;&lt;x&gt;"' in body  # escaped
    assert "<Record" not in body and "record=" not in body.lower()  # never recorded
    assert body.endswith("<Hangup/></Response>")
    assert "<Hangup/>" in line.refuse()


def test_mulaw_decoding_and_stream_events():
    pcm = ulaw_to_pcm16(bytes([0xFF, 0x00, 0x80]))
    assert struct.unpack("<3h", pcm) == (0, -32124, 32124)
    start = {"event": "start", "start": {"customParameters": {"session": "call_1", "token": "t"}}}
    assert stream_event(start) == ("start", {"session": "call_1", "token": "t"})
    media = {"event": "media", "media": {"payload": base64.b64encode(bytes([0xFF, 0xFF])).decode()}}
    assert stream_event(media) == ("media", b"\x00\x00\x00\x00")
    assert stream_event({"event": "stop"}) == ("stop", None)
    assert stream_event({"event": "mark"}) == ("other", None)
