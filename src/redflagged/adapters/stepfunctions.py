"""Starts the manager (component 12) on AWS: one Step Functions execution per job."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from botocore.exceptions import ClientError

from redflagged.application.ports import TransientError
from redflagged.domain.items import Item, item_to_dict


class StepFunctionsWorkflow:
    def __init__(self, client: Any, state_machine_arn: str) -> None:
        self.client = client
        self.state_machine_arn = state_machine_arn

    def start(self, job_id: str, item: Item, check_names: Sequence[str]) -> None:
        payload = {"job_id": job_id, "item": item_to_dict(item), "checks": list(check_names)}
        try:
            self.client.start_execution(
                stateMachineArn=self.state_machine_arn,
                name=job_id,  # the same job can never start twice
                input=json.dumps(payload),
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "ExecutionAlreadyExists":
                return
            if code in {"ThrottlingException", "ServiceUnavailable"}:
                raise TransientError(code) from exc
            raise
