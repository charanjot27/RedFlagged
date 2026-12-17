import json
from pathlib import Path

ASL = json.loads((Path(__file__).resolve().parents[2] / "infra" / "statemachine.asl.json").read_text())
ITEM_STATES = ASL["States"]["RunChecks"]["ItemProcessor"]["States"]


def all_states():
    yield from ASL["States"].items()
    yield from ITEM_STATES.items()


def test_every_task_has_time_limit_retry_and_catch():
    tasks = [(n, s) for n, s in all_states() if s["Type"] == "Task"]
    assert len(tasks) >= 5
    for name, state in tasks:
        assert state.get("TimeoutSeconds"), name
        assert state["Retry"] and all(r["MaxAttempts"] <= 2 for r in state["Retry"]), name
        assert any("States.ALL" in c["ErrorEquals"] for c in state["Catch"]), name


def test_failures_become_not_completed_results():
    failed = ITEM_STATES["CheckFailed"]
    assert failed["Type"] == "Pass" and failed["Parameters"]["completed"] is False
    assert ITEM_STATES["RunCheck"]["Catch"][0]["Next"] == "CheckFailed"


def test_sandbox_branch():
    choice = ITEM_STATES["NeedsSandbox"]
    values = {c["Variable"] for alt in choice["Choices"] for c in alt["Or"]}
    assert values == {"$.check"}
    assert {c["StringEquals"] for alt in choice["Choices"] for c in alt["Or"]} == {"link", "tool"}
    assert ITEM_STATES["PrepareSandbox"]["Next"] == "SandboxNeeded"
    assert ITEM_STATES["RunSandbox"]["Resource"] == "arn:aws:states:::ecs:runTask.sync"
    assert ITEM_STATES["RunSandbox"]["Next"] == "CollectSandbox"
    assert ITEM_STATES["RunSandbox"]["Catch"][0]["Next"] == "CollectSandbox"  # a crash still gets collected


def test_finish_runs_after_all_checks():
    assert ASL["States"]["RunChecks"]["Next"] == "Finish"
    assert ASL["States"]["Finish"]["Parameters"]["Payload"]["results.$"] == "$.results"


def test_substitutions_are_all_provided_by_the_template():
    template = (Path(__file__).resolve().parents[2] / "infra" / "template.yaml").read_text()
    text = json.dumps(ASL)
    import re

    for name in set(re.findall(r"\$\{(\w+)\}", text)):
        assert f"{name}:" in template, name
