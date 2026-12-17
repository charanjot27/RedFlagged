import json

import pytest

from redflagged.adapters.local_blobs import LocalBlobStore
from redflagged.adapters.sandbox_fargate import FargateSandboxRunner, result_key
from redflagged.application.ports import SandboxTask, TransientError


class FakeEcs:
    def __init__(self, blobs, statuses=("RUNNING", "STOPPED"), failures=None, upload=True):
        self.blobs, self.statuses, self.failures, self.upload = blobs, list(statuses), failures, upload
        self.calls, self.stopped = [], []

    def run_task(self, **kwargs):
        self.calls.append(kwargs)
        if self.failures:
            return {"tasks": [], "failures": self.failures}
        if self.upload:
            report = {"final_url": "https://x.example/", "video": "video.mp4", "video_key": "evil/override"}
            self.blobs.put(result_key("job_1", "link"), json.dumps(report).encode())
        return {"tasks": [{"taskArn": "arn:task/1"}], "failures": []}

    def describe_tasks(self, **kwargs):
        status = self.statuses.pop(0) if self.statuses else "RUNNING"
        return {"tasks": [{"lastStatus": status}]}

    def stop_task(self, **kwargs):
        self.stopped.append(kwargs)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


TASK = SandboxTask(kind="link", job_id="job_1", inputs={"url": "https://x.example/"}, timeout_seconds=30)


def make(tmp_path, **ecs_kwargs):
    blobs = LocalBlobStore(tmp_path)
    ecs = FakeEcs(blobs, **ecs_kwargs)
    clock = Clock()
    runner = FargateSandboxRunner(
        ecs, blobs, "cluster", "taskdef", ["subnet-1"], ["sg-1"], clock=clock, sleep=clock.sleep
    )
    return runner, ecs, blobs


def test_run_starts_private_task_and_reads_report(tmp_path):
    runner, ecs, blobs = make(tmp_path)
    report = runner.run(TASK)
    call = ecs.calls[0]
    assert call["launchType"] == "FARGATE"
    assert call["networkConfiguration"]["awsvpcConfiguration"]["assignPublicIp"] == "DISABLED"
    env = {e["name"]: e["value"] for e in call["overrides"]["containerOverrides"][0]["environment"]}
    assert set(env) == {"CHECK_KIND", "TASK_URL", "RESULT_PUT_URL", "VIDEO_PUT_URL"}
    assert (
        json.loads(blobs.get("sandbox-tasks/job_1/link/task.json"))["inputs"]["url"] == "https://x.example/"
    )
    assert report["video_key"] == "evidence/job_1.mp4"
    assert "video" not in report


def test_capacity_failure_is_transient(tmp_path):
    runner, _, _ = make(tmp_path, failures=[{"reason": "RESOURCE:MEMORY"}])
    with pytest.raises(TransientError):
        runner.run(TASK)


def test_other_failure_is_an_error(tmp_path):
    runner, _, _ = make(tmp_path, failures=[{"reason": "MISSING task definition"}])
    with pytest.raises(RuntimeError):
        runner.run(TASK)


def test_task_that_never_stops_is_stopped(tmp_path):
    runner, ecs, _ = make(tmp_path, statuses=())
    with pytest.raises(TimeoutError):
        runner.run(TASK)
    assert ecs.stopped and ecs.stopped[0]["task"] == "arn:task/1"


def test_missing_report_raises(tmp_path):
    runner, _, _ = make(tmp_path, upload=False)
    with pytest.raises(RuntimeError, match="no report"):
        runner.run(TASK)


def test_bad_ids_are_refused(tmp_path):
    runner, _, _ = make(tmp_path)
    with pytest.raises(ValueError):
        runner.read_result("../etc", "link")
