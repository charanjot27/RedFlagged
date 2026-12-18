import json

import pytest

from redflagged.domain.evidence import SCHEMA_VERSION, CheckResult, Evidence, Strength


def test_round_trip_matches_the_agreed_shape():
    result = CheckResult(
        "link",
        True,
        (Evidence("link", Strength.PROOF, "The page sent the fake OTP to another website"),),
        video_key="evidence/job_123.mp4",
        duration_ms=6500,
    )
    data = json.loads(json.dumps(result.to_dict("job_123")))
    assert set(data) == {
        "schema_version",
        "job_id",
        "check",
        "completed",
        "evidence",
        "video_key",
        "duration_ms",
    }
    assert data["schema_version"] == SCHEMA_VERSION
    assert data["evidence"] == [
        {"strength": "PROOF", "reason": "The page sent the fake OTP to another website"}
    ]
    assert CheckResult.from_dict(data) == result


@pytest.mark.parametrize(
    "bad",
    [
        {"check": "link", "schema_version": 99, "completed": True},
        {"check": "link", "schema_version": 1, "completed": True, "evidence": "nope"},
        {
            "check": "link",
            "schema_version": 1,
            "completed": True,
            "evidence": [{"strength": "SAFE", "reason": "x"}],
        },
        {"check": "link", "schema_version": 1, "completed": True, "evidence": [{"reason": "x"}]},
        {"schema_version": 1},
    ],
)
def test_malformed_results_become_failed_checks(bad):
    result = CheckResult.from_dict(bad)
    assert not result.completed


def test_completed_must_be_exactly_true():
    assert not CheckResult.from_dict({"check": "x", "schema_version": 1, "completed": "yes"}).completed


def test_non_clue_evidence_in_failed_result_is_dropped():
    data = {
        "check": "tool",
        "schema_version": 1,
        "completed": False,
        "evidence": [{"strength": "PROOF", "reason": "p"}, {"strength": "CLUE", "reason": "c"}],
    }
    result = CheckResult.from_dict(data)
    assert [e.strength for e in result.evidence] == [Strength.CLUE]


def test_evidence_must_belong_to_its_check():
    with pytest.raises(ValueError):
        CheckResult("a", True, (Evidence("b", Strength.CLUE, "x"),))
