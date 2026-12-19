"""Paid API (HTTP API, payload v2) and the call-session endpoint.

POST /v1/checks                  send an item           (X-Api-Key)
GET  /v1/checks/{id}             read the result         (X-Api-Key, only the client that asked)
POST /v1/checks/{id}/feedback    "this was wrong"        (X-Api-Key; human review, never training)
POST /v1/calls/session           live call permission    (rate limited per address)
POST /v1/devices                 phone app sign-up: returns a device key (rate limited per address)
GET  /v1/numbers/{number}        how many people reported a caller (X-Api-Key)
POST /v1/numbers/{number}/report report a scam caller, once per device (X-Api-Key)
POST /v1/calls/protect           "Add Red Flagged to the call": a one-time code (X-Api-Key)
GET  /v1/calls/protect/{id}/alerts?token=&since=   live warnings for that call (watch token)
GET  /v1/health                  is the service up? (no key; no secrets in the answer)

Errors are always {"error": "<plain-words message>", "code": "<stable code>", "request_id": "..."},
and every response carries an X-Request-Id header. The full contract is docs/openapi.yaml.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any

from redflagged.application.call_protection import ProtectionError
from redflagged.application.check_item import ChatRef
from redflagged.application.language import pick_language
from redflagged.application.reply import Outcome
from redflagged.bootstrap import App, app_from_env
from redflagged.domain.evidence import Strength
from redflagged.domain.fingerprint import (
    file_fingerprint,
    keyed_hash,
    link_fingerprint,
    number_fingerprint,
    text_fingerprint,
)
from redflagged.domain.items import CheckName, Item, ItemKind
from redflagged.domain.retention import NUMBER_REPORT_TTL
from redflagged.domain.verdict import decide
from redflagged.entrypoints import call_session
from redflagged.entrypoints.health import health
from redflagged.entrypoints.http import body_bytes, header, response

log = logging.getLogger()
log.setLevel(logging.INFO)

MAX_BODY_BYTES = 28 * 1024 * 1024  # 20 MB file after base64
MAX_TEXT_CHARS = 8000
FEEDBACK_TTL = 90 * 86400
CALL_SESSIONS_PER_HOUR = 10
DEVICES_PER_HOUR = 5
#: Reports needed before the app warns about a number. Reports alone never block anyone.
NUMBER_WARN_REPORTS = 3


def hash_api_key(key: str) -> str:
    """API keys are long random strings, so a plain SHA-256 is enough to avoid storing them."""
    return hashlib.sha256(key.encode()).hexdigest()


def new_api_key() -> str:
    return "rf_" + uuid.uuid4().hex + uuid.uuid4().hex


#: Stable error codes clients can switch on. The message beside them is for people.
ERROR_CODES = {
    400: "invalid_input",
    401: "not_signed_in",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    413: "too_large",
    429: "too_many_requests",
    500: "internal",
    503: "unavailable",
}

MSG_NO_KEY = "Sign-in key missing. Send the X-Api-Key header (get a key from POST /v1/devices)."
MSG_BAD_KEY = "This key is not valid any more. Sign up again with POST /v1/devices."
MSG_SLOW_DOWN = "Too many checks right now. Please wait a minute and try again."
MSG_NOT_FOUND = "We could not find that check. It may have expired."
MSG_INTERNAL = "Something went wrong on our side. Please try again in a moment."


class ApiError(Exception):
    def __init__(self, status: int, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code or ERROR_CODES.get(status, "error")


def _client(event: Mapping[str, Any], app: App) -> dict[str, Any]:
    key = header(event, "X-Api-Key")
    if not key:
        raise ApiError(401, MSG_NO_KEY)
    client = app.store.lookup(hash_api_key(key))
    if not client or client.get("disabled"):
        raise ApiError(401, MSG_BAD_KEY)
    if not app.store.allow(f"api:{client['client_id']}", app.settings.api_checks_per_minute, 60):
        raise ApiError(429, MSG_SLOW_DOWN)
    if client.get("kind") == "device" and not app.store.allow(
        f"device:{client['client_id']}", app.settings.checks_per_hour * 3, 3600
    ):
        # Phone apps also look up callers, so they get a little more than a Telegram user.
        raise ApiError(429, MSG_SLOW_DOWN)
    return client


def _source_key(event: Mapping[str, Any], app: App) -> str:
    source = str(((event.get("requestContext") or {}).get("http") or {}).get("sourceIp") or "unknown")
    return hashlib.sha256(app.fingerprint_key + source.encode()).hexdigest()[:32]


def _json(event: Mapping[str, Any]) -> dict[str, Any]:
    raw = body_bytes(event)
    if len(raw) > MAX_BODY_BYTES:
        raise ApiError(413, "That is too big to check (the limit is 20 MB). Please don't open it yet.")
    try:
        data = json.loads(raw or b"{}")
    except ValueError as exc:
        raise ApiError(400, "The request must be JSON.") from exc
    if not isinstance(data, dict):
        raise ApiError(400, "The request must be a JSON object.")
    return data


LANGUAGES = ("en", "hi", "pa", "hinglish")


def resolve_language(requested: object, text: str = "", detector: Any = None) -> str:
    """A supported answer language. "auto" (or anything unknown) picks one from the item itself:
    its script, Hinglish words, then Amazon Comprehend when it is switched on."""
    lang = str(requested or "en").strip().lower()
    if lang in LANGUAGES:
        return lang
    if lang == "auto":
        return pick_language(text, detector, default="en")
    return "en"


def _item(data: Mapping[str, Any], app: App) -> tuple[Item, str]:
    try:
        kind = ItemKind(str(data.get("type", "")))
    except ValueError as exc:
        kinds = ", ".join(k.value for k in ItemKind)
        raise ApiError(400, f"Tell us what to check: type must be one of {kinds}.") from exc
    language = resolve_language(
        data.get("language"),
        str(data.get("text") or data.get("caption") or ""),
        getattr(app, "language_detector", None),
    )
    key = app.fingerprint_key
    if kind is ItemKind.LINK:
        url = str(data.get("url") or "").strip()
        if not url.lower().startswith(("http://", "https://")) or len(url) > 4000:
            raise ApiError(400, "That does not look like a web link. Links start with http:// or https://.")
        return Item(kind=kind, url=url, language=language), link_fingerprint(key, url)
    if kind is ItemKind.TEXT:
        text = str(data.get("text") or "")
        if not text.strip() or len(text) > MAX_TEXT_CHARS:
            raise ApiError(400, f"Paste a message to check (up to {MAX_TEXT_CHARS} characters).")
        from redflagged.domain.items import extract_urls

        urls = extract_urls(text)
        return Item(kind=kind, text=text, url=urls[0] if urls else None, language=language), text_fingerprint(
            key, text
        )
    try:
        blob = base64.b64decode(str(data.get("file_base64") or ""), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ApiError(400, "The file could not be read. Send it as base64 in file_base64.") from exc
    if not blob:
        raise ApiError(400, "Attach the file to check (file_base64).")
    if len(blob) > app.settings.max_file_mb * 1_048_576:
        limit = app.settings.max_file_mb
        raise ApiError(
            413, f"That file is too big to check (the limit is {limit} MB). Please don't open it yet."
        )
    filename = os.path.basename(str(data.get("filename") or "file"))[:200]
    blob_key = f"incoming/{uuid.uuid4().hex}"
    app.blobs.put(blob_key, blob)
    item = Item(
        kind=kind,
        blob_key=blob_key,
        filename=filename,
        size_bytes=len(blob),
        caption=str(data["caption"])[:1000] if data.get("caption") else None,
        declared_purpose=str(data["declared_purpose"])[:300] if data.get("declared_purpose") else None,
        language=language,
    )
    return item, file_fingerprint(blob)


def _owns(app: App, client: Mapping[str, Any], job_id: str) -> bool:
    mine = ChatRef("api", str(client["client_id"])).encode()
    return any(ref.split("|")[:2] == mine.split("|")[:2] for ref in app.store.waiters(job_id))


def post_check(event: Mapping[str, Any], app: App) -> dict[str, Any]:
    client = _client(event, app)
    item, fingerprint = _item(_json(event), app)
    ref = ChatRef("api", str(client["client_id"]), item.language)
    submission = app.service.submit(item, fingerprint, ref)
    app.store.add_waiter(submission.job_id, ref.encode())  # also records who may read the result
    log.info("api check kind=%s client=%s", item.kind.value, client["client_id"])
    if submission.cached and submission.outcome is not None:
        return response(
            200, {"job_id": submission.job_id, "status": "DONE", "outcome": submission.outcome.to_dict()}
        )
    return response(202, {"job_id": submission.job_id, "status": "RUNNING"})


VIEW_SECONDS = 3600


def view_token(app: App, job_id: str, expires: int) -> str:
    """A read-only link to one result, so "See evidence" opens in any browser without the device key."""
    secret = hashlib.sha256(b"evidence-view|" + app.fingerprint_key).digest()
    sig = hmac.new(secret, f"{job_id}|{expires}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"{expires}.{sig}"


def _view_allowed(app: App, job_id: str, token: str) -> bool:
    expires, _, _sig = token.partition(".")
    if not expires.isdigit() or int(expires) < time.time():
        return False
    return hmac.compare_digest(view_token(app, job_id, int(expires)), token)


def get_check(event: Mapping[str, Any], app: App, job_id: str) -> dict[str, Any]:
    view = str((event.get("queryStringParameters") or {}).get("view") or "")
    if view:
        if not _view_allowed(app, job_id, view):
            raise ApiError(404, "This evidence link has expired. Open the check again from the app.")
    else:
        client = _client(event, app)
        if not _owns(app, client, job_id):
            raise ApiError(404, MSG_NOT_FOUND)
    result = app.service.result(job_id)
    if result is None:
        raise ApiError(404, MSG_NOT_FOUND)
    result["media"] = _media_links(app, result.get("outcome"))
    outcome = result.get("outcome")
    if isinstance(outcome, Mapping):
        language = _answer_language(event, app, job_id)
        # The same simple-words answer the bot sends, so apps never write their own verdict text.
        result["reply"] = app.service.reply.compose(
            Outcome.from_dict(dict(outcome)), language, speak=False
        ).text
        token = view_token(app, job_id, int(time.time()) + VIEW_SECONDS)
        result["evidence_path"] = f"evidence.html?job={job_id}&view={token}"
    return response(200, result)


def _answer_language(event: Mapping[str, Any], app: App, job_id: str) -> str:
    """The language asked for; "auto" (or none) means the language the item was checked in."""
    asked = str((event.get("queryStringParameters") or {}).get("language") or "auto")
    if asked in LANGUAGES:
        return asked
    job = app.store.get_job(job_id) or {}
    item = job.get("item") if isinstance(job.get("item"), Mapping) else {}
    return resolve_language((item or {}).get("language"))


def _media_links(app: App, outcome: Any) -> dict[str, str]:
    """Short-lived links to the evidence video and pictures (e.g. both photos, the marked changes)."""
    if not isinstance(outcome, Mapping):
        return {}
    keys: dict[str, str] = {}
    if outcome.get("video_key"):
        keys["video"] = str(outcome["video_key"])
    for name, key in dict(outcome.get("artifacts") or {}).items():
        if isinstance(key, str) and key.startswith(("evidence/", "photo-index/")):
            keys[str(name)] = key
    links = {}
    for name, key in keys.items():
        try:
            links[name] = app.blobs.presign_get(key, 600)
        except Exception:
            log.warning("could not sign a link for %s", name)
    return links


def post_feedback(event: Mapping[str, Any], app: App, job_id: str) -> dict[str, Any]:
    client = _client(event, app)
    if not _owns(app, client, job_id):
        raise ApiError(404, MSG_NOT_FOUND)
    data = _json(event)
    app.store.save_feedback(
        job_id,
        {
            "client_id": client["client_id"],
            "expected": str(data.get("expected_verdict") or "")[:40],
            "comment": str(data.get("comment") or "")[:1000],
            "status": "NEEDS_HUMAN_REVIEW",
        },
        FEEDBACK_TTL,
    )
    return response(202, {"status": "NEEDS_HUMAN_REVIEW"})


def post_call_session(
    event: Mapping[str, Any], app: App, credentials: Callable[[], Any] | None
) -> dict[str, Any]:
    if not app.store.allow(f"call-session:{_source_key(event, app)}", CALL_SESSIONS_PER_HOUR, 3600):
        raise ApiError(429, "Too many call sessions from this network. Please try again later.")
    data = _json(event)
    language = str(data.get("language") or "en")
    token = call_session.issue_token(call_session.session_secret(app.fingerprint_key))
    payload: dict[str, Any] = {"token": token, "expires_in": call_session.SESSION_SECONDS}
    if credentials is not None:
        payload["transcribe_url"] = call_session.transcribe_url(credentials(), app.settings.region, language)
    return response(200, payload)


def post_device(event: Mapping[str, Any], app: App) -> dict[str, Any]:
    """Phone app sign-up. No personal details: the key only links a device to its own checks."""
    if not app.store.allow(f"devices:{_source_key(event, app)}", DEVICES_PER_HOUR, 3600):
        raise ApiError(429, "Too many new sign-ups from this network. Please try again in an hour.")
    key = new_api_key()
    client_id = "dev_" + uuid.uuid4().hex[:16]
    app.store.add_api_key(hash_api_key(key), {"client_id": client_id, "name": "device", "kind": "device"})
    return response(201, {"api_key": key, "client_id": client_id})


def _number(raw: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if not 8 <= len(digits) <= 15:
        raise ApiError(400, "A phone number has 8 to 15 digits.")
    return digits


def get_quick_link(event: Mapping[str, Any], app: App) -> dict[str, Any]:
    """The address-only link check (look-alike names, private addresses, domain age): no throwaway
    browser, answers in about a second. For tools like Shield that check many destinations."""
    _client(event, app)
    url = str((event.get("queryStringParameters") or {}).get("url") or "")
    if not url.lower().startswith(("http://", "https://")) or len(url) > 4000:
        raise ApiError(400, "Send the link as ?url=https://…")
    check = app.checks.get(CheckName.LINK_DOMAIN)
    if check is None:
        raise ApiError(503, "The quick link check is not available on this server.")
    result = check.run(Item(kind=ItemKind.LINK, url=url))
    signals = [{"strength": e.strength.value, "reason": e.reason} for e in result.evidence]
    return response(
        200,
        {
            "verdict": decide([result]).value,
            # A strong sign on its own is enough for a warning about where data is going.
            "warn": any(e.strength is not Strength.CLUE for e in result.evidence),
            "signals": signals,
            "completed": result.completed,
        },
    )


def get_number(event: Mapping[str, Any], app: App, raw: str) -> dict[str, Any]:
    _client(event, app)
    count = app.store.count(number_fingerprint(app.fingerprint_key, _number(raw)))
    # Never "safe": no reports only means nobody has reported it to us yet.
    status = "REPORTED" if count >= NUMBER_WARN_REPORTS else "NO_WARNING"
    return response(200, {"status": status, "reports": count, "warn_at": NUMBER_WARN_REPORTS})


def post_number_report(event: Mapping[str, Any], app: App, raw: str) -> dict[str, Any]:
    client = _client(event, app)
    reporter = keyed_hash(app.fingerprint_key, f"reporter:{client['client_id']}")
    count = app.store.report(
        number_fingerprint(app.fingerprint_key, _number(raw)), reporter, NUMBER_REPORT_TTL
    )
    log.info("number reported client=%s", client["client_id"])  # never the number itself
    return response(202, {"reports": count})


def post_protect(event: Mapping[str, Any], app: App) -> dict[str, Any]:
    from redflagged.bootstrap import call_protection

    client = _client(event, app)
    try:
        ticket = call_protection(app).start(str(client["client_id"]))
    except ProtectionError as exc:
        raise ApiError(exc.status, str(exc)) from exc
    log.info("call protection started client=%s", client["client_id"])
    return response(201, ticket.to_dict())


def get_protect_alerts(event: Mapping[str, Any], app: App, session_id: str) -> dict[str, Any]:
    from redflagged.bootstrap import call_protection

    query = event.get("queryStringParameters") or {}
    since = str(query.get("since") or "0")
    try:
        result = call_protection(app).alerts(
            session_id, str(query.get("token") or ""), int(since) if since.isdigit() else 0
        )
    except ProtectionError as exc:
        raise ApiError(exc.status, str(exc)) from exc
    return response(200, result)


def _aws_credentials() -> Any:
    import boto3

    creds = boto3.Session().get_credentials()
    if creds is None:
        raise RuntimeError("no AWS credentials for Transcribe")
    return creds.get_frozen_credentials()


def _route(
    route: str, event: Mapping[str, Any], app: App, credentials: Callable[[], Any] | None
) -> dict[str, Any]:
    params = event.get("pathParameters") or {}
    job_id = str(params.get("id") or "")
    number = str(params.get("number") or "")
    if route == "GET /v1/health":
        return response(200, health(app))
    if route == "POST /v1/checks":
        return post_check(event, app)
    if route == "GET /v1/checks/{id}":
        return get_check(event, app, job_id)
    if route == "POST /v1/checks/{id}/feedback":
        return post_feedback(event, app, job_id)
    if route == "POST /v1/calls/session":
        return post_call_session(event, app, credentials)
    if route == "POST /v1/calls/protect":
        return post_protect(event, app)
    if route == "GET /v1/calls/protect/{id}/alerts":
        return get_protect_alerts(event, app, job_id)
    if route == "POST /v1/devices":
        return post_device(event, app)
    if route == "GET /v1/links/quick":
        return get_quick_link(event, app)
    if route == "GET /v1/numbers/{number}":
        return get_number(event, app, number)
    if route == "POST /v1/numbers/{number}/report":
        return post_number_report(event, app, number)
    raise ApiError(404, "There is nothing at this address.")


def _request_id(event: Mapping[str, Any]) -> str:
    given = str((event.get("requestContext") or {}).get("requestId") or "")
    return given[:64] if given else "req_" + uuid.uuid4().hex[:20]


def handle(
    event: Mapping[str, Any], app: App, credentials: Callable[[], Any] | None = _aws_credentials
) -> dict[str, Any]:
    route = str(event.get("routeKey") or "")
    request_id = _request_id(event)
    try:
        result = _route(route, event, app, credentials)
    except ApiError as exc:
        body = {"error": str(exc), "code": exc.code, "request_id": request_id}
        result = response(exc.status, body)
    except Exception:
        # Never the item or its text: only where it failed and the id to find it in the logs.
        log.exception("unexpected error route=%s request_id=%s", route, request_id)
        body = {"error": MSG_INTERNAL, "code": "internal", "request_id": request_id}
        result = response(500, body)
    result.setdefault("headers", {})["X-Request-Id"] = request_id
    return result


def handler(event: Mapping[str, Any], context: Any) -> dict[str, Any]:
    return handle(event, app_from_env())
