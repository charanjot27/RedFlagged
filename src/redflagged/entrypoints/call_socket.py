"""Live call mode over API Gateway WebSocket (/calls): finished sentences in, labels out.

Only the last 30 seconds of *text* are kept, for at most two hours, and deleted on disconnect.
Audio never reaches this function: it goes from the browser to Amazon Transcribe.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping
from typing import Any

from redflagged.application.wording import CALLBACK_ADVICE, lang
from redflagged.bootstrap import App, app_from_env
from redflagged.entrypoints.call_session import session_secret, verify_token

log = logging.getLogger()
log.setLevel(logging.INFO)

STATE_TTL = 2 * 3600
MAX_SENTENCE_CHARS = 1000


def _management(event: Mapping[str, Any]) -> Any:
    import boto3

    ctx = event["requestContext"]
    return boto3.client("apigatewaymanagementapi", endpoint_url=f"https://{ctx['domainName']}/{ctx['stage']}")


def handle(
    event: Mapping[str, Any],
    app: App,
    management: Callable[[Mapping[str, Any]], Any] = _management,
    now: Callable[[], float] = time.time,
) -> dict[str, Any]:
    ctx = event.get("requestContext") or {}
    route = ctx.get("routeKey")
    connection_id = str(ctx.get("connectionId") or "")

    if route == "$connect":
        token = str((event.get("queryStringParameters") or {}).get("token") or "")
        if verify_token(session_secret(app.fingerprint_key), token, now()) is None:
            return {"statusCode": 401}
        app.store.save_call_state(connection_id, {"sentences": []}, STATE_TTL)
        return {"statusCode": 200}

    if route == "$disconnect":
        app.store.delete_call_state(connection_id)
        return {"statusCode": 200}

    state = app.store.get_call_state(connection_id)
    if state is None:
        return {"statusCode": 403}
    try:
        body = json.loads(event.get("body") or "{}")
        sentence = str(body.get("sentence") or "")[:MAX_SENTENCE_CHARS]
        ts = float(body.get("ts") or now())
        language = lang(str(body.get("lang") or "en"))
    except (ValueError, TypeError, AttributeError):
        return {"statusCode": 400}
    if not sentence.strip() or app.call_guard is None:
        return {"statusCode": 200}

    state, alert = app.call_guard.on_sentence(state, sentence, ts)
    app.store.save_call_state(connection_id, state, STATE_TTL)
    payload: dict[str, Any] = alert.to_dict()
    if payload.get("level") == "WARN":
        payload["advice"] = CALLBACK_ADVICE[language]
    management(event).post_to_connection(ConnectionId=connection_id, Data=json.dumps(payload).encode())
    log.info("call label %s", payload.get("level"))
    return {"statusCode": 200}


def handler(event: Mapping[str, Any], context: Any) -> dict[str, Any]:
    return handle(event, app_from_env())
