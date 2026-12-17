"""Step Functions: build the Fargate task (one-time upload/download addresses, no AWS role)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from redflagged.bootstrap import App, app_from_env
from redflagged.entrypoints.sandbox_steps import capture_task, job_item, pascal, runner


def handle(event: Mapping[str, Any], app: App) -> dict[str, Any]:
    job_id, name, item = job_item(event)
    if name not in app.checks:
        from redflagged.domain.evidence import CheckResult

        return {
            "run": False,
            "result": CheckResult.failed(name.value, "check is not configured").to_dict(job_id),
        }
    task, early = capture_task(app, name, item)
    if task is None:  # the check stopped first (e.g. a private address): no container needed
        return {"run": False, "result": early.to_dict(job_id)}
    fargate = runner(app)
    context: dict[str, Any] = {"kind": task.kind}
    if task.kind == "link":
        url = str(task.inputs["url"])
        context.update(
            url=url, genuine=not bool(task.inputs.get("bait", True)), host=urlsplit(url).hostname or ""
        )
    return {
        "run": True,
        "overrides": pascal(fargate.task_overrides(task)),
        "network": pascal(fargate.network_configuration()),
        "context": context,
    }


def handler(event: Mapping[str, Any], context: Any) -> dict[str, Any]:
    return handle(event, app_from_env())
