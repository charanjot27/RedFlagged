import json

from redflagged.adapters.heuristic_text_model import HeuristicTextModel
from redflagged.application.call_guard import CallGuard


def feed(guard, sentences, start=0.0, step=3.0):
    state, alert = {}, None
    alerts = []
    for i, s in enumerate(sentences):
        state, alert = guard.on_sentence(state, s, start + i * step)
        alerts.append(alert)
    return state, alerts


def test_request_for_otp_warns():
    _, alerts = feed(
        CallGuard(), ["Hello sir, I am calling from your bank", "Please tell me the OTP you got"]
    )
    assert alerts[-1].level == "WARN"
    assert "OTP" in alerts[-1].reason


def test_otp_advice_never_warns():
    guard = CallGuard(HeuristicTextModel())
    _, alerts = feed(
        guard, ["Never share your OTP with anyone", "OTP kisi ko na batayein", "Do not share OTP"]
    )
    assert all(a.level != "WARN" for a in alerts)


def test_arrest_threat_plus_money_warns_across_sentences():
    _, alerts = feed(
        CallGuard(), ["This is the CBI, you are under digital arrest", "Transfer the money to clear it"]
    )
    assert alerts[-1].level == "WARN"


def test_two_high_scores_in_a_row_warn():
    class Model:
        version = "x"

        def score(self, text):
            return {"prize": 0.9, "normal": 0.1}

    _, alerts = feed(CallGuard(Model()), ["first", "second"])
    assert [a.level for a in alerts] == ["WATCH", "WARN"]


def test_window_forgets_old_sentences_and_state_is_json():
    guard = CallGuard(window_seconds=30)
    state, _ = guard.on_sentence({}, "This is the CBI, you are under digital arrest", 0)
    state, alert = guard.on_sentence(state, "Transfer the money", 100)
    assert alert.level != "WARN"
    assert len(state["window"]) == 1
    json.dumps(state)


def test_model_failure_still_runs_rules():
    class Broken:
        version = "x"

        def score(self, text):
            raise RuntimeError("down")

    _, alerts = feed(CallGuard(Broken()), ["Read out the OTP please"])
    assert alerts[0].level == "WARN"
