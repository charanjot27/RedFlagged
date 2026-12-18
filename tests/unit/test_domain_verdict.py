import itertools

import pytest

from redflagged.domain.evidence import CheckResult, Evidence, Strength
from redflagged.domain.verdict import Verdict, decide, deciding_evidence


def result(check: str, *strengths: Strength, completed: bool = True) -> CheckResult:
    return CheckResult(check, completed, tuple(Evidence(check, s, f"{check} {s.value}") for s in strengths))


def test_no_checks_is_not_sure():
    assert decide([]) is Verdict.NOT_SURE


def test_clean_completed_checks():
    assert decide([result("a"), result("b")]) is Verdict.NOTHING_BAD_FOUND


def test_proof_alone_is_danger():
    assert decide([result("a", Strength.PROOF), result("b")]) is Verdict.DANGER


def test_two_strong_from_different_checks_is_danger():
    assert decide([result("a", Strength.STRONG), result("b", Strength.STRONG)]) is Verdict.DANGER


def test_two_strong_from_same_check_is_not_sure():
    assert decide([result("a", Strength.STRONG, Strength.STRONG)]) is Verdict.NOT_SURE


def test_any_clue_is_not_sure():
    assert decide([result("a", Strength.CLUE), result("b")]) is Verdict.NOT_SURE


def test_failed_check_is_never_a_good_result():
    assert decide([result("a"), CheckResult.failed("b", "boom")]) is Verdict.NOT_SURE


def test_proof_beats_failed_check():
    assert decide([result("a", Strength.PROOF), CheckResult.failed("b", "boom")]) is Verdict.DANGER


@pytest.mark.parametrize(
    "combo", list(itertools.product([None, Strength.CLUE, Strength.STRONG, Strength.PROOF], repeat=3))
)
def test_every_mix_of_evidence(combo):
    results = [result(f"c{i}", *([s] if s else [])) for i, s in enumerate(combo)]
    strengths = [s for s in combo if s]
    expected = (
        Verdict.DANGER
        if Strength.PROOF in strengths or strengths.count(Strength.STRONG) >= 2
        else Verdict.NOT_SURE
        if strengths
        else Verdict.NOTHING_BAD_FOUND
    )
    assert decide(results) is expected


def test_reasons_are_strongest_first_and_unique():
    reasons = deciding_evidence(
        [result("a", Strength.CLUE), result("b", Strength.PROOF), result("c", Strength.STRONG)]
    )
    assert reasons == ["b PROOF", "c STRONG", "a CLUE"]
