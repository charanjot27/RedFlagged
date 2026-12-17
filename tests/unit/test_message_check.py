import pytest

from redflagged.adapters.heuristic_text_model import HeuristicTextModel
from redflagged.application.checks.message import MessageCheck
from redflagged.application.ports import TransientError
from redflagged.domain.evidence import Strength
from redflagged.domain.items import Item, ItemKind
from redflagged.domain.verdict import Verdict, decide


class FixedModel:
    version = "fixed"

    def __init__(self, scores=None, error=None):
        self.scores = scores or {}
        self.error = error

    def score(self, text):
        if self.error:
            raise self.error
        return self.scores


def text(t):
    return Item(kind=ItemKind.TEXT, text=t)


def test_secret_request_is_strong_but_alone_is_not_sure():
    result = MessageCheck(HeuristicTextModel()).run(text("Your account is blocked. Share the OTP now."))
    assert result.completed
    assert [e.strength for e in result.evidence] == [Strength.STRONG]
    assert "OTP" in result.evidence[0].reason
    assert decide([result]) is Verdict.NOT_SURE


def test_high_score_is_one_strong_signal():
    result = MessageCheck(FixedModel({"prize": 0.9, "job": 0.8, "normal": 0.1})).run(text("You won!"))
    assert len(result.evidence) == 1
    assert result.evidence[0].strength is Strength.STRONG
    assert result.evidence[0].details["label"] == "prize"


def test_middle_score_is_a_clue():
    result = MessageCheck(FixedModel({"job": 0.5, "normal": 0.5})).run(text("Work from home"))
    assert result.evidence[0].strength is Strength.CLUE


def test_normal_message_has_no_evidence():
    result = MessageCheck(HeuristicTextModel()).run(text("Are we meeting for lunch tomorrow?"))
    assert result.completed and not result.evidence
    assert decide([result]) is Verdict.NOTHING_BAD_FOUND


def test_empty_text_completes_without_evidence():
    result = MessageCheck(HeuristicTextModel()).run(text(""))
    assert result.completed and not result.evidence


def test_throttling_is_transient():
    with pytest.raises(TransientError):
        MessageCheck(FixedModel(error=RuntimeError("ThrottlingException: slow down"))).run(text("hi there"))


def test_other_model_errors_fail_the_check():
    result = MessageCheck(FixedModel(error=ValueError("bad"))).run(text("hi there"))
    assert not result.completed
    assert decide([result]) is Verdict.NOT_SURE
