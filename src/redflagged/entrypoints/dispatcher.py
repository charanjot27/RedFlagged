"""SQS -> Conversation. Failed messages are retried and, after three tries, land in the dead-letter queue."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from typing import Any

from redflagged.bootstrap import App, app_from_env

log = logging.getLogger()
log.setLevel(logging.INFO)


def handle(event: Mapping[str, Any], app: App) -> dict[str, Any]:
    failures = []
    if app.conversation is None:
        raise RuntimeError("Telegram is not configured")
    for record in event.get("Records", []):
        try:
            app.conversation.handle_update(json.loads(record["body"]))
        except Exception:
            log.exception("could not handle message %s", record.get("messageId"))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


def handler(event: Mapping[str, Any], context: Any) -> dict[str, Any]:
    return handle(event, app_from_env())
