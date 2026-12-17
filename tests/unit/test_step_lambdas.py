"""The Step Functions Lambdas: run_check, prepare_sandbox, collect_sandbox, finish, dispatcher."""

import json

from redflagged.adapters.sandbox_fargate import FargateSandboxRunner, result_key
from redflagged.application.check_item import ChatRef
from redflagged.application.checks.link import LinkCheck
from redflagged.domain.items import CheckName, Item, ItemKind, item_to_dict
from redflagged.domain.sites import GenuineSites
from redflagged.entrypoints import collect_sandbox, dispatcher, finish, prepare_sandbox, run_check
from tests.helpers import make_app, update


class PassthroughGuard:
    def __call__(self, url):
        return url


def with_fargate(app):
    runner = FargateSandboxRunner(None, app.blobs, "cluster", "taskdef", ["subnet-1"], ["sg-1"])
    app.extras["runner"] = runner
    app.checks[CheckName.LINK] = LinkCheck(runner, GenuineSites.default(), guard=PassthroughGuard())
    return runner


def link_event(job_id="job_abc"):
    item = Item(kind=ItemKind.LINK, url="https://win-prize.example/claim")
    return {"job_id": job_id, "check": "link", "item": item_to_dict(item)}


def test_run_check_returns_a_contract_result(tmp_path):
    app = make_app(tmp_path)
    item = Item(kind=ItemKind.TEXT, text="Share your OTP to claim the lottery prize now")
    out = run_check.handle({"job_id": "job_1", "check": "message", "item": item_to_dict(item)}, app)
    assert out["schema_version"] == 1 and out["check"] == "message" and out["job_id"] == "job_1"
    missing = run_check.handle({"job_id": "job_1", "check": "nope", "item": item_to_dict(item)}, app)
    assert missing["completed"] is False


def test_prepare_builds_pascal_case_fargate_overrides(tmp_path):
    app = make_app(tmp_path)
    with_fargate(app)
    out = prepare_sandbox.handle(link_event(), app)
    assert out["run"] is True
    env = {e["Name"]: e["Value"] for e in out["overrides"]["ContainerOverrides"][0]["Environment"]}
    assert {"TASK_URL", "RESULT_PUT_URL", "VIDEO_PUT_URL", "CHECK_KIND"} <= set(env)
    assert out["network"]["AwsvpcConfiguration"]["AssignPublicIp"] == "DISABLED"
    assert out["context"]["url"] == "https://win-prize.example/claim"


def test_collect_turns_the_report_into_evidence(tmp_path):
    app = make_app(tmp_path)
    with_fargate(app)
    prepared = prepare_sandbox.handle(link_event(), app)
    report = {
        "final_url": "https://win-prize.example/claim",
        "title": "Claim",
        "requests": [],
        "bait_leaks": [{"field": "otp", "host": "collector.example", "kind": "otp"}],
    }
    app.blobs.put(result_key("job_abc", "link"), json.dumps(report).encode())
    out = collect_sandbox.handle({**link_event(), "sandbox": prepared}, app)
    assert out["check"] == "link" and out["schema_version"] == 1


def test_collect_without_report_is_a_failed_check(tmp_path):
    app = make_app(tmp_path)
    with_fargate(app)
    prepared = prepare_sandbox.handle(link_event("job_none"), app)
    out = collect_sandbox.handle({**link_event("job_none"), "sandbox": prepared}, app)
    assert out["completed"] is False


def test_finish_decides_and_replies(tmp_path, capsys):
    app = make_app(tmp_path)
    app.store.create_job(
        "job_f",
        {
            "status": "RUNNING",
            "fingerprint": "text:x",
            "item": item_to_dict(Item(kind=ItemKind.TEXT, text="x")),
            "checks": ["message"],
        },
        600,
    )
    app.store.add_waiter("job_f", ChatRef("telegram", "42").encode())
    results = [
        {
            "schema_version": 1,
            "check": "message",
            "completed": True,
            "evidence": [{"strength": "PROOF", "reason": "asked for OTP"}],
        }
    ]
    assert finish.handle({"job_id": "job_f", "results": results}, app)["verdict"] == "DANGER"
    assert "DANGER" in app.messenger.texts_for("42")[0]
    assert '"metric": "verdict"' in capsys.readouterr().out


def test_dispatcher_reports_partial_failures(tmp_path):
    app = make_app(tmp_path)
    event = {
        "Records": [
            {"messageId": "m1", "body": json.dumps(update(1, "/start"))},
            {"messageId": "m2", "body": "not json"},
        ]
    }
    assert dispatcher.handle(event, app) == {"batchItemFailures": [{"itemIdentifier": "m2"}]}
