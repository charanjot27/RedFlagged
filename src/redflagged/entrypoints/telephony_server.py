"""The Red Flagged phone line: Twilio webhooks and the live audio stream of protected calls.

A long-running service (Lambda cannot hold a call's audio WebSocket): `redflagged telephony` on
your computer (behind an https tunnel such as ngrok) or the ECS service in infra/template.yaml.

POST /v1/telephony/twilio/voice    a call reached our number: ask for the 6-digit code
POST /v1/telephony/twilio/code     the code was typed: announce, then stream the audio to us
POST /v1/telephony/twilio/status   the call ended
GET  /telephony/stream             Twilio Media Streams WebSocket (8 kHz mu-law)
GET  /healthz

Every webhook must carry a valid X-Twilio-Signature. An audio stream is accepted only with the
session token we put in our own answer. No audio is stored, logged or forwarded anywhere but the
speech service.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from aiohttp import WSMsgType, web

from redflagged.adapters.twilio import TwilioLine, stream_event, valid_request
from redflagged.application.call_protection import MAX_CALL_SECONDS, CallProtection
from redflagged.application.ports import CallLine, SpeechToText
from redflagged.application.protected_stream import run_protected_stream

log = logging.getLogger(__name__)

ENDED = {"completed", "busy", "failed", "no-answer", "canceled"}
MAX_MESSAGE_BYTES = 64 * 1024
CALLSID_TTL = 2 * 3600

Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


def make_app(
    protection: CallProtection,
    speech: SpeechToText,
    auth_token: Callable[[], str],
    public_url: str,
    stream_url: str,
    language: str = "hi-IN",
    line: CallLine | None = None,
) -> web.Application:
    line = line or TwilioLine()
    public_url = public_url.rstrip("/")

    def twiml(body: str) -> web.Response:
        return web.Response(text=body, content_type=line.content_type)

    def signed(handler: Callable[[web.Request, dict[str, str]], Awaitable[web.Response]]) -> Handler:
        async def wrapper(request: web.Request) -> web.StreamResponse:
            form = await request.post()
            params = [(k, str(v)) for k, v in form.items()]
            url = public_url + request.path_qs  # the address Twilio was told to call
            token = await asyncio.to_thread(auth_token)
            if not valid_request(token, url, params, request.headers.get("X-Twilio-Signature")):
                log.warning("rejected an unsigned telephony request")
                return web.Response(status=403, text="forbidden")
            return await handler(request, dict(params))

        return wrapper

    async def voice(request: web.Request, params: dict[str, str]) -> web.Response:
        return twiml(line.ask_for_code(public_url + "/v1/telephony/twilio/code"))

    async def code(request: web.Request, params: dict[str, str]) -> web.Response:
        session_id = await asyncio.to_thread(protection.redeem, params.get("Digits", ""))
        if session_id is None:
            return twiml(line.refuse())
        call_sid = params.get("CallSid", "")
        if call_sid:
            await asyncio.to_thread(
                protection.store.save_call_state,
                f"protect-callsid:{call_sid}",
                {"session_id": session_id},
                CALLSID_TTL,
            )
        token = protection.stream_token(session_id)
        return twiml(line.protect(stream_url, session_id, token, MAX_CALL_SECONDS))

    async def status(request: web.Request, params: dict[str, str]) -> web.Response:
        if params.get("CallStatus") in ENDED and params.get("CallSid"):
            mapped = await asyncio.to_thread(
                protection.store.get_call_state, f"protect-callsid:{params['CallSid']}"
            )
            if mapped:
                await asyncio.to_thread(protection.end, str(mapped["session_id"]))
        return web.Response(status=204)

    async def stream(request: web.Request) -> web.StreamResponse:
        ws = web.WebSocketResponse(max_msg_size=MAX_MESSAGE_BYTES, heartbeat=30)
        await ws.prepare(request)
        queue: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=500)
        session_id = ""
        worker: asyncio.Task[int] | None = None

        async def frames() -> AsyncIterator[bytes]:
            while (chunk := await queue.get()) is not None:
                yield chunk

        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                kind, value = stream_event(json.loads(msg.data))
                if kind == "start" and worker is None:
                    session_id = value["session"]
                    allowed = await asyncio.to_thread(protection.stream_allowed, session_id, value["token"])
                    if not allowed:
                        log.warning("rejected an audio stream without a valid session token")
                        break
                    worker = asyncio.create_task(
                        run_protected_stream(protection, speech, session_id, frames(), language)
                    )
                elif kind == "media" and worker is not None:
                    if queue.full():
                        queue.get_nowait()  # speech is behind: drop the oldest audio, never block the call
                    queue.put_nowait(value)
                elif kind == "stop":
                    break
        except (ValueError, KeyError):
            log.warning("malformed audio stream message")
        finally:
            await queue.put(None)
            if worker is not None:
                await worker
            await ws.close()
        return ws

    async def health(request: web.Request) -> web.Response:
        return web.Response(text="ok")

    app = web.Application(client_max_size=MAX_MESSAGE_BYTES)
    app.add_routes(
        [
            web.post("/v1/telephony/twilio/voice", signed(voice)),
            web.post("/v1/telephony/twilio/code", signed(code)),
            web.post("/v1/telephony/twilio/status", signed(status)),
            web.get("/telephony/stream", stream),
            web.get("/healthz", health),
        ]
    )
    return app


def from_settings() -> web.Application:
    """Build the phone line from environment settings (local or AWS)."""
    from redflagged.bootstrap import app_from_env, call_protection

    app = app_from_env()
    settings = app.settings
    for name in ("join_number", "telephony_public_url", "telephony_public_wss"):
        if not getattr(settings, name):
            raise SystemExit(
                f"Set {name.upper().replace('JOIN_NUMBER', 'RF_JOIN_NUMBER')} first (docs/calls.md)."
            )
    if not (settings.twilio_auth_token or settings.twilio_secret_arn):
        raise SystemExit("Set TWILIO_AUTH_TOKEN or TWILIO_SECRET_ARN first (docs/calls.md).")

    def auth_token() -> str:
        if settings.twilio_auth_token:
            return settings.twilio_auth_token
        cache = app.extras.get("secret_cache")
        if cache is None:
            import boto3

            from redflagged.adapters.secrets import SecretCache

            cache = app.extras["secret_cache"] = SecretCache(
                boto3.client("secretsmanager", region_name=settings.region)
            )
        return str(cache.get(settings.twilio_secret_arn)["auth_token"])

    from redflagged.adapters.transcribe_stream import TranscribeSpeechToText

    return make_app(
        call_protection(app),
        TranscribeSpeechToText(settings.region),
        auth_token,
        settings.telephony_public_url,
        settings.telephony_public_wss,
        language=settings.call_languages[0],
    )


def serve(host: str = "127.0.0.1", port: int = 8093) -> None:
    web.run_app(
        from_settings(), host=host, port=port, print=lambda *_: print(json.dumps({"listening": port}))
    )


def main() -> Any:  # container entry point
    logging.basicConfig(level=logging.INFO)
    serve(host="0.0.0.0", port=8093)  # noqa: S104 - inside the container, behind the load balancer


if __name__ == "__main__":
    main()
