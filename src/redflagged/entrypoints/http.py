"""Small helpers for API Gateway HTTP API (payload v2) events."""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from typing import Any


def header(event: Mapping[str, Any], name: str) -> str:
    headers = event.get("headers") or {}
    lower = name.lower()
    for key, value in headers.items():
        if key.lower() == lower:
            return str(value)
    return ""


def body_bytes(event: Mapping[str, Any]) -> bytes:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        return base64.b64decode(raw)
    return str(raw).encode("utf-8")


def response(status: int, payload: Any = None, headers: Mapping[str, str] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            **(headers or {}),
        },
    }
    if payload is not None:
        out["body"] = json.dumps(payload, ensure_ascii=False)
    return out
