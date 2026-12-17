"""Step Functions: read what the throwaway computer reported and turn it into evidence."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from redflagged.bootstrap import App, app_from_env
from redflagged.domain.evidence import CheckResult
from redflagged.domain.items import CheckName
from redflagged.entrypoints.sandbox_steps import job_item, runner

log = logging.getLogger()


def handle(event: Mapping[str, Any], app: App) -> dict[str, Any]:
    job_id, name, item = job_item(event)
    sandbox = dict(event.get("sandbox") or {})
    context = dict(sandbox.get("context") or {})
    try:
        report = runner(app).read_result(job_id, str(context.get("kind") or name.value))
    except (RuntimeError, ValueError) as exc:
        log.warning("no sandbox report for %s: %s", job_id, exc)
        return CheckResult.failed(name.value, str(exc)).to_dict(job_id)
    check: Any = app.checks[name]
    if name is CheckName.LINK:
        result = check.judge(str(context["url"]), bool(context.get("genuine")), report)
    else:
        result = check.evidence_from_report(report, item.declared_purpose or "")
    return CheckResult.from_dict(result.to_dict(job_id)).to_dict(job_id)


def handler(event: Mapping[str, Any], context: Any) -> dict[str, Any]:
    return handle(event, app_from_env())
