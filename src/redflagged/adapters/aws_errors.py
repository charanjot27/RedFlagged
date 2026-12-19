"""Turns AWS throttling into TransientError (retried by the manager); other errors pass through."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from botocore.exceptions import ClientError

from redflagged.application.ports import TransientError

_TRANSIENT = {
    "ThrottlingException",
    "ProvisionedThroughputExceededException",
    "TooManyRequestsException",
    "ServiceUnavailableException",
    "InternalServerException",
    "InternalServerError",
    "LimitExceededException",
}


def call[T](service: str, fn: Callable[..., T], **kwargs: Any) -> T:
    try:
        return fn(**kwargs)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in _TRANSIENT:
            raise TransientError(service) from exc
        raise
