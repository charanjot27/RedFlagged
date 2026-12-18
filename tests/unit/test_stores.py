"""The same behaviour from every memory adapter: in-memory, SQLite and DynamoDB (moto)."""

import threading

import boto3
import pytest
from moto import mock_aws

from redflagged.adapters.dynamodb import DynamoStore
from redflagged.adapters.memory_store import InMemoryStore
from redflagged.adapters.sqlite_store import SqliteStore


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture(params=["memory", "sqlite", "dynamodb"])
def env(request, tmp_path, monkeypatch):
    clock = Clock()
    if request.param == "memory":
        yield InMemoryStore(clock), clock
    elif request.param == "sqlite":
        store = SqliteStore(tmp_path / "m.sqlite3", clock)
        yield store, clock
        store.close()
    else:
        monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
        with mock_aws():
            ddb = boto3.resource("dynamodb", region_name="ap-south-1")
            table = ddb.create_table(
                TableName="memory",
                BillingMode="PAY_PER_REQUEST",
                AttributeDefinitions=[
                    {"AttributeName": "PK", "AttributeType": "S"},
                    {"AttributeName": "SK", "AttributeType": "S"},
                ],
                KeySchema=[
                    {"AttributeName": "PK", "KeyType": "HASH"},
                    {"AttributeName": "SK", "KeyType": "RANGE"},
                ],
            )
            yield DynamoStore(table, clock), clock


def test_results_expire(env):
    store, clock = env
    store.save("fp", {"verdict": "DANGER", "score": 0.5}, 60)
    assert store.find("fp") == {"verdict": "DANGER", "score": 0.5}
    clock.now += 61
    assert store.find("fp") is None


def test_claim_lets_only_one_job_run(env):
    store, clock = env
    assert store.claim("fp", "job_a", 60) is None
    assert store.claim("fp", "job_b", 60) == "job_a"
    store.release("fp", "job_b")  # not the owner: no effect
    assert store.claim("fp", "job_c", 60) == "job_a"
    store.release("fp", "job_a")
    assert store.claim("fp", "job_d", 60) is None
    clock.now += 61
    assert store.claim("fp", "job_e", 60) is None  # an expired claim can be taken over


def test_jobs_waiters_and_evidence(env):
    store, _ = env
    store.create_job("j1", {"status": "RUNNING", "item": {"kind": "text"}}, 600)
    store.update_job("j1", {"status": "DONE", "outcome": {"verdict": "NOT_SURE", "checked_at": 1.5}})
    job = store.get_job("j1")
    assert job["status"] == "DONE" and job["outcome"]["checked_at"] == 1.5 and job["item"] == {"kind": "text"}
    with pytest.raises(LookupError):
        store.update_job("missing", {"status": "DONE"})
    store.add_waiter("j1", "telegram|1|en")
    store.add_waiter("j1", "telegram|1|en")
    store.add_waiter("j1", "telegram|2|hi")
    assert sorted(store.waiters("j1")) == ["telegram|1|en", "telegram|2|hi"]
    store.save_evidence("j1", {"check": "message", "completed": True}, 600)
    store.save_evidence("j1", {"check": "link", "completed": False}, 600)
    assert sorted(e["check"] for e in store.evidence("j1")) == ["link", "message"]


def test_users_and_delete(env):
    store, _ = env
    store.save_user("u1", {"language": "hi", "consent_at": 5})
    assert store.get_user("u1")["language"] == "hi"
    store.delete_user("u1")
    assert store.get_user("u1") is None


def test_dedup_and_rate_limit(env):
    store, clock = env
    assert store.first_time("update:1", 100)
    assert not store.first_time("update:1", 100)
    clock.now += 101
    assert store.first_time("update:1", 100)
    assert [store.allow("u", 2, 3600) for _ in range(3)] == [True, True, False]


def test_number_reports_count_people_not_reports(env):
    store, _ = env
    assert store.report("n1", "r1", 100) == 1
    assert store.report("n1", "r1", 100) == 1
    assert store.report("n1", "r2", 100) == 2
    assert store.count("n1") == 2 and store.count("n2") == 0


def test_api_keys_call_state_feedback(env):
    store, _ = env
    store.add_api_key("h", {"client_id": "c1"})
    assert store.lookup("h") == {"client_id": "c1"}
    assert store.lookup("other") is None
    store.save_call_state("conn", {"window": [[1.0, "hello"]]}, 60)
    assert store.get_call_state("conn") == {"window": [[1.0, "hello"]]}
    store.delete_call_state("conn")
    assert store.get_call_state("conn") is None
    store.save_feedback("j1", {"comment": "wrong"}, 60)


def test_sqlite_claim_is_atomic_across_threads(tmp_path):
    store = SqliteStore(tmp_path / "m.sqlite3")
    winners = []

    def race(i):
        if store.claim("fp", f"job_{i}", 60) is None:
            winners.append(i)

    threads = [threading.Thread(target=race, args=(i,)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(winners) == 1
