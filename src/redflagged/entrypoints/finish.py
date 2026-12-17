"""Step Functions final task: rules decide, the result is remembered, everyone waiting gets a reply."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from redflagged.bootstrap import App, app_from_env
from redflagged.domain.evidence import CheckResult


def handle(event: Mapping[str, Any], app: App) -> dict[str, Any]:
    job_id = str(event["job_id"])
    results = [CheckResult.from_dict(r) for r in event.get("results", []) if isinstance(r, Mapping)]
    outcome = app.service.finish(job_id, results)
    # One JSON line per verdict: the Danger-spike metric filter counts these (no content, no ids of people).
    print(json.dumps({"metric": "verdict", "verdict": outcome.verdict.value, "kind": outcome.kind.value}))
    return {"job_id": job_id, "verdict": outcome.verdict.value}


def handler(event: Mapping[str, Any], context: Any) -> dict[str, Any]:
    return handle(event, app_from_env())
