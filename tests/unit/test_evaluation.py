import pytest

from redflagged.application.evaluation import Scored, add_error, render, score
from redflagged.domain.verdict import Verdict

D, N, OK = Verdict.DANGER, Verdict.NOT_SURE, Verdict.NOTHING_BAD_FOUND


def test_counts_hits_misses_and_false_alarms():
    report = score(
        [
            Scored("link/en", "bad", D),
            Scored("link/en", "bad", N),
            Scored("link/en", "bad", OK),
            Scored("link/en", "genuine", OK),
            Scored("link/en", "genuine", N),
            Scored("link/en", "genuine", D),
        ]
    )
    g = report.groups["link/en"]
    assert (g.caught, g.soft_miss, g.hard_miss) == (1, 1, 1)
    assert (g.clear, g.soft_false_alarm, g.hard_false_alarm) == (1, 1, 1)
    assert g.catch_rate == pytest.approx(1 / 3)
    assert g.hard_false_alarm_rate == pytest.approx(1 / 3)
    assert report.total.bad == 3


def test_limits_fail_per_group_and_errors_always_fail():
    report = score([Scored("text/hi", "bad", OK), Scored("text/en", "genuine", OK)])
    add_error(report, "text/en")
    problems = report.failures(max_hard_miss=0.05, max_hard_false_alarm=0.02)
    assert any(p.startswith("text/hi: hard miss") for p in problems)
    assert any("could not be checked" in p for p in problems)


def test_empty_groups_have_no_rates_and_render():
    report = score([Scored("tool/en", "genuine", OK)])
    assert report.groups["tool/en"].catch_rate is None
    assert "tool/en" in render(report)


def test_unknown_label_is_rejected():
    with pytest.raises(ValueError):
        score([Scored("x", "maybe", OK)])
