"""Shared pieces of the Step Functions sandbox path (prepare -> ecs:runTask.sync -> collect).

The checks themselves decide what the throwaway computer is given: we run the real LinkCheck /
ToolCheck with a runner that only *captures* the task, so the inputs are built in one place.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from redflagged.application.ports import SandboxTask
from redflagged.bootstrap import App
from redflagged.domain.evidence import CheckResult
from redflagged.domain.items import SANDBOX_CHECKS, CheckName, Item, item_from_dict


class _Captured(Exception):
    pass


class CaptureRunner:
    def __init__(self) -> None:
        self.task: SandboxTask | None = None

    def run(self, task: SandboxTask) -> dict[str, Any]:
        self.task = task
        raise _Captured


def job_item(event: Mapping[str, Any]) -> tuple[str, CheckName, Item]:
    job_id = str(event["job_id"])
    name = CheckName(str(event["check"]))
    if name not in SANDBOX_CHECKS:
        raise ValueError(f"{name.value} does not use the sandbox")
    item = item_from_dict(dict(event["item"]))
    return job_id, name, replace(item, extra={**item.extra, "job_id": job_id})


def capture_task(app: App, name: CheckName, item: Item) -> tuple[SandboxTask | None, CheckResult]:
    """Returns the task the check would run, or (None, result) if it stopped before the sandbox."""
    check = copy.copy(app.checks[name])
    runner = CaptureRunner()
    check.runner = runner  # type: ignore[attr-defined]
    result = check.run(item)
    return runner.task, result


def runner(app: App) -> Any:
    found = app.extras.get("runner")
    if found is None:
        raise RuntimeError("the Fargate sandbox is not configured (SANDBOX_CLUSTER)")
    return found


def pascal(value: Any) -> Any:
    """boto3 uses camelCase; Step Functions' ECS integration expects PascalCase keys."""
    if isinstance(value, dict):
        return {k[:1].upper() + k[1:]: pascal(v) for k, v in value.items()}
    if isinstance(value, list):
        return [pascal(v) for v in value]
    return value
