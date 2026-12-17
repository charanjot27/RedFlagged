"""Telegram webhook: check the secret header, put the update on the queue, return at once.

Kept deliberately light (no full App) so a cold start stays fast.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
from collections.abc import Mapping
from typing import Any

from redflagged.entrypoints.http import body_bytes, header, response

log = logging.getLogger()
log.setLevel(logging.INFO)

MAX_UPDATE_BYTES = 256 * 1024
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"  # noqa: S105 - a header name, not a secret

_state: dict[str, Any] = {}


def _webhook_secret() -> str:
    if "secret" not in _state:
        arn = os.environ.get("TELEGRAM_SECRET_ARN", "")
        if arn:
            import boto3

            from redflagged.adapters.secrets import SecretCache

            _state["secret"] = SecretCache(boto3.client("secretsmanager")).get(arn).get("webhook_secret", "")
        else:
            _state["secret"] = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    return str(_state["secret"])


def _queue() -> Any:
    if "queue" not in _state:
        import boto3

        from redflagged.adapters.sqs import SqsQueue

        _state["queue"] = SqsQueue(boto3.client("sqs"), os.environ["QUEUE_URL"])
    return _state["queue"]


def handle(event: Mapping[str, Any], secret: str, queue: Any) -> dict[str, Any]:
    if not secret or not hmac.compare_digest(header(event, SECRET_HEADER).encode(), secret.encode()):
        return response(401, {"error": "unauthorised"})
    body = body_bytes(event)
    if len(body) > MAX_UPDATE_BYTES:
        return response(413, {"error": "too large"})
    try:
        update = json.loads(body)
    except ValueError:
        return response(400, {"error": "not json"})
    if not isinstance(update, dict) or "update_id" not in update:
        return response(400, {"error": "not a telegram update"})
    queue.send(body.decode("utf-8"))
    log.info("queued update %s", update["update_id"])
    return response(200, {"ok": True})


def handler(event: Mapping[str, Any], context: Any) -> dict[str, Any]:
    return handle(event, _webhook_secret(), _queue())
