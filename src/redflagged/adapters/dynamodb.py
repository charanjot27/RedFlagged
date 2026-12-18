"""Component 13 on AWS: every memory port on ONE DynamoDB table (section 6).

DynamoDB deletes expired items lazily (often hours later), so every read also checks
``expires_at`` itself.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from botocore.exceptions import ClientError

from redflagged.application.ports import TransientError

_TRANSIENT = frozenset(
    {
        "ProvisionedThroughputExceededException",
        "ThrottlingException",
        "RequestLimitExceeded",
        "InternalServerError",
        "ServiceUnavailable",
    }
)
_WAITERS_TTL = 7 * 86400


def _to_dynamo(value: Any) -> Any:
    """Floats are not allowed by boto3; round-trip through JSON with Decimal."""
    return json.loads(json.dumps(value), parse_float=Decimal)


def _from_dynamo(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamo(v) for v in value]
    if isinstance(value, set):
        return {_from_dynamo(v) for v in value}
    return value


class DynamoStore:
    def __init__(self, table: Any, clock: Callable[[], float] = time.time) -> None:
        self.table = table
        self._clock = clock

    # -- helpers --------------------------------------------------------------------------

    def _call(self, fn: Callable[..., Any], **kwargs: Any) -> Any:
        try:
            return fn(**kwargs)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in _TRANSIENT:
                raise TransientError(code) from exc
            raise

    def _is_conditional_failure(self, exc: ClientError) -> bool:
        return exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"

    def _expiry(self, ttl_seconds: float) -> int | None:
        return int(self._clock() + ttl_seconds) if ttl_seconds else None

    def _get(self, pk: str, sk: str) -> dict[str, Any] | None:
        resp = self._call(self.table.get_item, Key={"PK": pk, "SK": sk}, ConsistentRead=True)
        item = resp.get("Item")
        if not item:
            return None
        expires = item.get("expires_at")
        if expires is not None and float(expires) <= self._clock():
            return None
        data: dict[str, Any] = _from_dynamo(item)
        return data

    def _put(self, pk: str, sk: str, body: dict[str, Any], ttl_seconds: float = 0) -> None:
        item = {"PK": pk, "SK": sk, **_to_dynamo(body)}
        expires = self._expiry(ttl_seconds)
        if expires:
            item["expires_at"] = expires
        self._call(self.table.put_item, Item=item)

    @staticmethod
    def _payload(item: dict[str, Any] | None) -> dict[str, Any] | None:
        if item is None:
            return None
        data = item.get("data")
        return dict(data) if isinstance(data, dict) else None

    # -- ResultCache ----------------------------------------------------------------------

    def find(self, fingerprint: str) -> dict[str, Any] | None:
        return self._payload(self._get(f"ITEM#{fingerprint}", "RESULT"))

    def save(self, fingerprint: str, result: dict[str, Any], ttl_seconds: int) -> None:
        self._put(f"ITEM#{fingerprint}", "RESULT", {"data": result}, ttl_seconds)

    def claim(self, fingerprint: str, job_id: str, ttl_seconds: int) -> str | None:
        now = int(self._clock())
        try:
            self._call(
                self.table.put_item,
                Item={
                    "PK": f"ITEM#{fingerprint}",
                    "SK": "LOCK",
                    "job_id": job_id,
                    "expires_at": now + ttl_seconds,
                },
                ConditionExpression="attribute_not_exists(PK) OR expires_at <= :now",
                ExpressionAttributeValues={":now": now},
            )
            return None
        except ClientError as exc:
            if not self._is_conditional_failure(exc):
                raise
        current = self._get(f"ITEM#{fingerprint}", "LOCK")
        if current is None:  # expired between the two calls: try once more
            return self.claim(fingerprint, job_id, ttl_seconds)
        return str(current["job_id"])

    def release(self, fingerprint: str, job_id: str) -> None:
        try:
            self._call(
                self.table.delete_item,
                Key={"PK": f"ITEM#{fingerprint}", "SK": "LOCK"},
                ConditionExpression="job_id = :j",
                ExpressionAttributeValues={":j": job_id},
            )
        except ClientError as exc:
            if not self._is_conditional_failure(exc):
                raise

    # -- JobStore -------------------------------------------------------------------------

    def create_job(self, job_id: str, meta: dict[str, Any], ttl_seconds: int) -> None:
        self._put(f"JOB#{job_id}", "META", {"data": meta}, ttl_seconds)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        return self._payload(self._get(f"JOB#{job_id}", "META"))

    def update_job(self, job_id: str, fields: dict[str, Any]) -> None:
        names = {f"#f{i}": k for i, k in enumerate(fields)}
        values = {f":v{i}": _to_dynamo(v) for i, v in enumerate(fields.values())}
        sets = ", ".join(f"#data.#f{i} = :v{i}" for i in range(len(fields)))
        try:
            self._call(
                self.table.update_item,
                Key={"PK": f"JOB#{job_id}", "SK": "META"},
                UpdateExpression=f"SET {sets}",
                ConditionExpression="attribute_exists(PK)",
                ExpressionAttributeNames={"#data": "data", **names},
                ExpressionAttributeValues=values,
            )
        except ClientError as exc:
            if self._is_conditional_failure(exc):
                raise LookupError(job_id) from exc
            raise

    def add_waiter(self, job_id: str, chat_ref: str) -> None:
        self._call(
            self.table.update_item,
            Key={"PK": f"JOB#{job_id}", "SK": "WAITERS"},
            UpdateExpression="ADD refs :r SET expires_at = :e",
            ExpressionAttributeValues={":r": {chat_ref}, ":e": int(self._clock() + _WAITERS_TTL)},
        )

    def waiters(self, job_id: str) -> list[str]:
        item = self._get(f"JOB#{job_id}", "WAITERS")
        return sorted(item.get("refs", set())) if item else []

    def save_evidence(self, job_id: str, result: dict[str, Any], ttl_seconds: int) -> None:
        self._put(f"JOB#{job_id}", f"EVIDENCE#{result['check']}", {"data": result}, ttl_seconds)

    def evidence(self, job_id: str) -> list[dict[str, Any]]:
        resp = self._call(
            self.table.query,
            KeyConditionExpression="PK = :pk AND begins_with(SK, :sk)",
            ExpressionAttributeValues={":pk": f"JOB#{job_id}", ":sk": "EVIDENCE#"},
            ConsistentRead=True,
        )
        now = self._clock()
        out = []
        for raw in resp.get("Items", []):
            if raw.get("expires_at") is not None and float(raw["expires_at"]) <= now:
                continue
            out.append(dict(_from_dynamo(raw["data"])))
        return out

    # -- UserStore ------------------------------------------------------------------------

    def get_user(self, user_id: str) -> dict[str, Any] | None:
        return self._payload(self._get(f"USER#{user_id}", "PROFILE"))

    def save_user(self, user_id: str, profile: dict[str, Any]) -> None:
        self._put(f"USER#{user_id}", "PROFILE", {"data": profile})

    def delete_user(self, user_id: str) -> None:
        resp = self._call(
            self.table.query,
            KeyConditionExpression="PK = :pk",
            ExpressionAttributeValues={":pk": f"USER#{user_id}"},
        )
        for raw in resp.get("Items", []):
            self._call(self.table.delete_item, Key={"PK": raw["PK"], "SK": raw["SK"]})

    # -- Dedup / RateLimiter --------------------------------------------------------------

    def first_time(self, key: str, ttl_seconds: int) -> bool:
        now = int(self._clock())
        try:
            self._call(
                self.table.put_item,
                Item={"PK": f"UPDATE#{key}", "SK": "SEEN", "expires_at": now + ttl_seconds},
                ConditionExpression="attribute_not_exists(PK) OR expires_at <= :now",
                ExpressionAttributeValues={":now": now},
            )
            return True
        except ClientError as exc:
            if self._is_conditional_failure(exc):
                return False
            raise

    def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        now = self._clock()
        window = int(now // window_seconds)
        resp = self._call(
            self.table.update_item,
            Key={"PK": f"RATE#{key}#{window}", "SK": "COUNT"},
            UpdateExpression="ADD n :one SET expires_at = if_not_exists(expires_at, :e)",
            ExpressionAttributeValues={":one": 1, ":e": int((window + 1) * window_seconds + 60)},
            ReturnValues="UPDATED_NEW",
        )
        return int(resp["Attributes"]["n"]) <= limit

    # -- NumberReports --------------------------------------------------------------------

    def report(self, number_fp: str, reporter_fp: str, ttl_seconds: int) -> int:
        resp = self._call(
            self.table.update_item,
            Key={"PK": f"NUMBER#{number_fp}", "SK": "REPORTS"},
            UpdateExpression="ADD reporters :r SET expires_at = :e",
            ExpressionAttributeValues={":r": {reporter_fp}, ":e": int(self._clock() + ttl_seconds)},
            ReturnValues="ALL_NEW",
        )
        return len(resp["Attributes"]["reporters"])

    def count(self, number_fp: str) -> int:
        item = self._get(f"NUMBER#{number_fp}", "REPORTS")
        return len(item.get("reporters", set())) if item else 0

    # -- ApiKeys --------------------------------------------------------------------------

    def add_api_key(self, key_hash: str, client: dict[str, Any]) -> None:
        self._put(f"APIKEY#{key_hash}", "CLIENT", {"data": client})

    def lookup(self, key_hash: str) -> dict[str, Any] | None:
        return self._payload(self._get(f"APIKEY#{key_hash}", "CLIENT"))

    # -- live calls (text only, never audio) ----------------------------------------------

    def get_call_state(self, connection_id: str) -> dict[str, Any] | None:
        return self._payload(self._get(f"CALL#{connection_id}", "STATE"))

    def save_call_state(self, connection_id: str, state: dict[str, Any], ttl_seconds: int) -> None:
        self._put(f"CALL#{connection_id}", "STATE", {"data": state}, ttl_seconds)

    def delete_call_state(self, connection_id: str) -> None:
        self._call(self.table.delete_item, Key={"PK": f"CALL#{connection_id}", "SK": "STATE"})

    # -- feedback (human review only, never training) -------------------------------------

    def save_feedback(self, job_id: str, feedback: dict[str, Any], ttl_seconds: int) -> None:
        self._put(f"JOB#{job_id}", f"FEEDBACK#{int(self._clock() * 1000)}", {"data": feedback}, ttl_seconds)
