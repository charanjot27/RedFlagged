"""SageMaker endpoints for the MuRIL text model and a deepfake detector (boto3 runtime client)."""

from __future__ import annotations

import base64
import json
from collections.abc import Sequence
from typing import Any

from redflagged.application.ports import TransientError

_TRANSIENT_CODES = {"ThrottlingException", "ModelNotReadyException", "ServiceUnavailable", "InternalFailure"}


def _invoke(client: Any, endpoint: str, payload: dict[str, Any]) -> Any:
    try:
        resp = client.invoke_endpoint(
            EndpointName=endpoint,
            ContentType="application/json",
            Accept="application/json",
            Body=json.dumps(payload).encode(),
        )
    except Exception as exc:
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
        if code in _TRANSIENT_CODES or "Throttl" in code or "NotReady" in code:
            raise TransientError(f"SageMaker {code}") from exc
        raise
    return json.loads(resp["Body"].read())


class SageMakerTextModel:
    """Expects the response of models/muril/inference.py: {"scores": {label: score}}."""

    def __init__(self, client: Any, endpoint_name: str, version: str) -> None:
        self.client = client
        self.endpoint_name = endpoint_name
        self.version = version

    def score(self, text: str) -> dict[str, float]:
        data = _invoke(self.client, self.endpoint_name, {"inputs": text[:2000]})
        scores = data.get("scores", data) if isinstance(data, dict) else {}
        return {str(k): float(v) for k, v in scores.items()}


class SageMakerDeepfakeDetector:
    """Sends base64 JPEG frames and WAV audio.

    Expects {"scores": {"picture": .., "voice": .., "lips": ..}}.
    """

    def __init__(self, client: Any, endpoint_name: str, version: str) -> None:
        self.client = client
        self.endpoint_name = endpoint_name
        self.version = version

    def score(self, frames: Sequence[bytes], audio: bytes | None) -> dict[str, float]:
        payload = {
            "frames": [base64.b64encode(f).decode() for f in frames],
            "audio": base64.b64encode(audio).decode() if audio else None,
        }
        data = _invoke(self.client, self.endpoint_name, payload)
        return {str(k): float(v) for k, v in dict(data.get("scores", {})).items()}
