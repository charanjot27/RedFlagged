import csv
from pathlib import Path

from redflagged.adapters.heuristic_text_model import SCAM_LABELS, HeuristicTextModel

DATA = Path(__file__).resolve().parents[2] / "models" / "data" / "sample_messages.csv"


def _rows():
    with DATA.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _top(scores):
    return max(scores[label] for label in SCAM_LABELS)


def test_scores_are_bounded():
    scores = HeuristicTextModel().score("anything at all")
    assert set(scores) == {*SCAM_LABELS, "normal"}
    assert all(0.0 <= v <= 1.0 for v in scores.values())


def test_scams_score_above_normal_in_every_language():
    model = HeuristicTextModel()
    rows = _rows()
    for language in ("en", "hi", "pa", "hinglish"):
        scam = [
            _top(model.score(r["text"])) for r in rows if r["language"] == language and r["label"] != "normal"
        ]
        normal = [
            _top(model.score(r["text"])) for r in rows if r["language"] == language and r["label"] == "normal"
        ]
        assert scam and normal
        assert sum(scam) / len(scam) > sum(normal) / len(normal) + 0.3, language
        assert max(normal) < 0.35, language


def test_otp_warning_is_not_a_scam():
    assert _top(HeuristicTextModel().score("Your OTP is 4821. Never share your OTP with anyone.")) < 0.35


def test_family_words_alone_are_not_a_scam_signal():
    from redflagged.adapters.heuristic_text_model import HeuristicTextModel

    model = HeuristicTextModel()
    for normal in (
        "Hi beta, reached home safely. Dinner at 8.",
        "Mummy call me when free",
        "Papa happy birthday!",
    ):
        assert model.score(normal)["family_emergency"] < 0.35, normal
    scam = model.score("Mummy accident ho gaya hai, jaldi 20000 rupaye is UPI par bhejo, kisi ko mat batana")
    assert scam["family_emergency"] >= 0.6
