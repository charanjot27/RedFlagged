"""Runs a sandbox script as a fresh Fargate task in the separate sandbox account.

The task gets one-time HTTPS addresses (presigned S3 URLs) to read its task and write its report
and video. It has no AWS role, no public IP, and its security group only reaches the egress proxy.
Step Functions can run the same task with ``ecs:runTask.sync``: build the overrides with
``task_overrides()`` and collect the report afterwards with ``read_result()``.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from typing import Any

from redflagged.application.ports import BlobStore, SandboxTask, TransientError

log = logging.getLogger(__name__)

KIND_RE = re.compile(r"^[a-z]+$")
JOB_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
START_ALLOWANCE_SECONDS = 120  # image pull and start-up on top of the task's own limit
URL_LIFETIME_SECONDS = 1800
MAX_REPORT_BYTES = 5 * 1024 * 1024
_TRANSIENT_FAILURES = ("RESOURCE", "CAPACITY", "AGENT", "THROTTL")


def _check_ids(job_id: str, kind: str) -> None:
    if not KIND_RE.match(kind):
        raise ValueError(f"bad sandbox kind {kind!r}")
    if not JOB_RE.match(job_id):
        raise ValueError(f"bad job id {job_id!r}")


def task_key(job_id: str, kind: str) -> str:
    return f"sandbox-tasks/{job_id}/{kind}/task.json"


def result_key(job_id: str, kind: str) -> str:
    return f"sandbox-results/{job_id}/{kind}/report.json"


def video_key(job_id: str) -> str:
    return f"evidence/{job_id}.mp4"


class FargateSandboxRunner:
    def __init__(
        self,
        ecs: Any,
        blobs: BlobStore,
        cluster: str,
        task_definition: str,
        subnets: list[str],
        security_groups: list[str],
        container_name: str = "sandbox",
        poll_seconds: float = 3,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.ecs = ecs
        self.blobs = blobs
        self.cluster = cluster
        self.task_definition = task_definition
        self.subnets = subnets
        self.security_groups = security_groups
        self.container_name = container_name
        self.poll_seconds = poll_seconds
        self.clock = clock
        self.sleep = sleep

    def task_overrides(self, task: SandboxTask) -> dict[str, Any]:
        """Store the task and return ECS ``overrides`` with its one-time addresses."""
        _check_ids(task.job_id, task.kind)
        doc = {
            "kind": task.kind,
            "job_id": task.job_id,
            "timeout_seconds": task.timeout_seconds,
            "inputs": dict(task.inputs),
        }
        tkey = task_key(task.job_id, task.kind)
        self.blobs.put(tkey, json.dumps(doc).encode("utf-8"), "application/json")
        env = {
            "CHECK_KIND": task.kind,
            "TASK_URL": self.blobs.presign_get(tkey, URL_LIFETIME_SECONDS),
            "RESULT_PUT_URL": self.blobs.presign_put(
                result_key(task.job_id, task.kind), URL_LIFETIME_SECONDS, "application/json"
            ),
            "VIDEO_PUT_URL": self.blobs.presign_put(video_key(task.job_id), URL_LIFETIME_SECONDS, None),
        }
        return {
            "containerOverrides": [
                {
                    "name": self.container_name,
                    "command": [task.kind],
                    "environment": [{"name": k, "value": v} for k, v in env.items()],
                }
            ]
        }

    def network_configuration(self) -> dict[str, Any]:
        return {
            "awsvpcConfiguration": {
                "subnets": self.subnets,
                "securityGroups": self.security_groups,
                "assignPublicIp": "DISABLED",
            }
        }

    def run(self, task: SandboxTask) -> dict[str, Any]:
        response = self.ecs.run_task(
            cluster=self.cluster,
            taskDefinition=self.task_definition,
            launchType="FARGATE",
            count=1,
            networkConfiguration=self.network_configuration(),
            overrides=self.task_overrides(task),
            startedBy="redflagged-sandbox",
        )
        failures = response.get("failures") or []
        tasks = response.get("tasks") or []
        if failures or not tasks:
            reason = "; ".join(str(f.get("reason")) for f in failures) or "no task started"
            if any(word in reason.upper() for word in _TRANSIENT_FAILURES):
                raise TransientError(f"Fargate could not start the task: {reason}")
            raise RuntimeError(f"Fargate could not start the task: {reason}")
        arn = tasks[0]["taskArn"]
        self._wait_until_stopped(arn, task.timeout_seconds + START_ALLOWANCE_SECONDS)
        return self.read_result(task.job_id, task.kind)

    def _wait_until_stopped(self, arn: str, limit: float) -> None:
        deadline = self.clock() + limit
        while self.clock() < deadline:
            described = self.ecs.describe_tasks(cluster=self.cluster, tasks=[arn])
            status = (described.get("tasks") or [{}])[0].get("lastStatus")
            if status == "STOPPED":
                return
            self.sleep(self.poll_seconds)
        self.ecs.stop_task(cluster=self.cluster, task=arn, reason="Red Flagged time limit")
        raise TimeoutError("sandbox task exceeded its time limit")

    def read_result(self, job_id: str, kind: str) -> dict[str, Any]:
        """Read the report the task uploaded. Missing or garbled reports raise RuntimeError."""
        _check_ids(job_id, kind)
        try:
            raw = self.blobs.get(result_key(job_id, kind))
        except Exception as exc:
            raise RuntimeError(f"sandbox left no report: {exc}") from exc
        if len(raw) > MAX_REPORT_BYTES:
            raise RuntimeError("sandbox report is too large")
        try:
            report = json.loads(raw)
        except ValueError as exc:
            raise RuntimeError(f"sandbox report is not valid JSON: {exc}") from exc
        if not isinstance(report, dict):
            raise RuntimeError("sandbox report is not an object")
        report.pop("video_key", None)  # only we decide where evidence lives
        if report.pop("video", None):
            report["video_key"] = video_key(job_id)
        return report
