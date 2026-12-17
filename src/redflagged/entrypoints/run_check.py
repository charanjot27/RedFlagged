"""Step Functions task: run ONE check for a job and return its CheckResult (never a verdict).

Temporary faults are raised so that Step Functions retries them; anything else becomes a
failed check (Not sure).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from redflagged.application.ports import TransientError
from redflagged.bootstrap import App, app_from_env
from redflagged.domain.evidence import CheckResult
from redflagged.domain.items import CheckName, item_from_dict

log = logging.getLogger()


def handle(event: Mapping[str, Any], app: App) -> dict[str, Any]:
    job_id = str(event["job_id"])
    name = str(event["check"])
    try:
        check = app.checks[CheckName(name)]
    except (ValueError, KeyError):
        return CheckResult.failed(name, "check is not configured").to_dict(job_id)
    item = item_from_dict(dict(event["item"]))
    item = replace(item, extra={**item.extra, "job_id": job_id})
    try:
        result = check.run(item)
    except TransientError:
        raise
    except Exception as exc:
        log.exception("check %s crashed", name)
        result = CheckResult.failed(name, f"{type(exc).__name__}: {exc}")
    if result.check != name:
        result = CheckResult.failed(name, f"check returned {result.check!r}")
    return result.to_dict(job_id)


def handler(event: Mapping[str, Any], context: Any) -> dict[str, Any]:
    return handle(event, app_from_env())
