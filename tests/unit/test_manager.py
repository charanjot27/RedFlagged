import time

from redflagged.application.manager import Manager
from redflagged.application.ports import TransientError
from redflagged.domain.evidence import CheckResult
from redflagged.domain.items import CheckName, Item, ItemKind

ITEM = Item(kind=ItemKind.TEXT, text="hello")


class Fake:
    def __init__(self, name, behaviour):
        self.name = name
        self.behaviour = behaviour
        self.calls = 0

    def run(self, item):
        self.calls += 1
        return self.behaviour(self)


def ok(check):
    return CheckResult(check.name.value, True)


def test_runs_checks_in_parallel_and_returns_all():
    a, b = Fake(CheckName.MESSAGE, ok), Fake(CheckName.NEWS, ok)
    results = Manager({a.name: a, b.name: b}).run(ITEM, [CheckName.MESSAGE, CheckName.NEWS])
    assert [r.check for r in results] == ["message", "news"]
    assert all(r.completed for r in results)


def test_retries_transient_errors_twice_then_fails():
    def flaky(check):
        raise TransientError("throttled")

    check = Fake(CheckName.MESSAGE, flaky)
    [result] = Manager({check.name: check}, retry_backoff_seconds=0).run(ITEM, [CheckName.MESSAGE])
    assert check.calls == 3
    assert not result.completed


def test_transient_then_success():
    def once(check):
        if check.calls == 1:
            raise TransientError("blip")
        return ok(check)

    check = Fake(CheckName.MESSAGE, once)
    [result] = Manager({check.name: check}, retry_backoff_seconds=0).run(ITEM, [CheckName.MESSAGE])
    assert result.completed and check.calls == 2


def test_crash_is_not_retried_and_becomes_not_completed():
    def crash(check):
        raise RuntimeError("bug")

    check = Fake(CheckName.MESSAGE, crash)
    [result] = Manager({check.name: check}).run(ITEM, [CheckName.MESSAGE])
    assert check.calls == 1
    assert not result.completed and "RuntimeError" in result.error


def test_time_limit():
    def slow(check):
        time.sleep(2)
        return ok(check)

    check = Fake(CheckName.MESSAGE, slow)
    start = time.monotonic()
    [result] = Manager(
        {check.name: check}, timeouts={CheckName.MESSAGE: 0.1}, retries=0, retry_backoff_seconds=0
    ).run(ITEM, [CheckName.MESSAGE])
    assert time.monotonic() - start < 1.5
    assert not result.completed and "time limit" in result.error


def test_wrong_check_name_and_missing_check():
    liar = Fake(CheckName.MESSAGE, lambda c: CheckResult("news", True))
    results = Manager({liar.name: liar}).run(ITEM, [CheckName.MESSAGE, CheckName.NEWS])
    assert [r.completed for r in results] == [False, False]
