from redflagged.application.reply import Outcome, ReplyService, explanation_is_acceptable
from redflagged.domain.items import ItemKind
from redflagged.domain.verdict import Verdict


def outcome(verdict=Verdict.DANGER, reasons=("The page sent the fake OTP to another website",), **kw):
    return Outcome("job_1", kw.pop("kind", ItemKind.LINK), verdict, tuple(reasons), "r", "m", 0.0, **kw)


class Explainer:
    def __init__(self, text=None, error=None):
        self.text, self.error = text, error

    def explain(self, verdict, reasons, language, kind):
        if self.error:
            raise self.error
        return self.text


def test_danger_has_helpline_and_evidence():
    reply = ReplyService().compose(outcome(), "en")
    assert "1930" in reply.text and "fake OTP" in reply.text and not reply.used_explainer


def test_hindi_headline():
    assert "ख़तरा" in ReplyService().compose(outcome(), "hi").text


def test_good_explanation_is_used():
    reply = ReplyService(Explainer("This website took a made-up code and sent it to strangers.")).compose(
        outcome(), "en"
    )
    assert reply.used_explainer


def test_explainer_saying_safe_is_rejected():
    reply = ReplyService(Explainer("Do not worry, this page is safe.")).compose(outcome(), "en")
    assert not reply.used_explainer


def test_explainer_adding_link_is_rejected():
    reply = ReplyService(Explainer("Read more at https://evil.example")).compose(outcome(), "en")
    assert not reply.used_explainer


def test_explainer_changing_verdict_is_rejected():
    assert not explanation_is_acceptable("Nothing bad was found here.", Verdict.DANGER, ["x"])


def test_explainer_failure_uses_ready_written_reply():
    reply = ReplyService(Explainer(error=RuntimeError("bedrock down"))).compose(outcome(), "en")
    assert not reply.used_explainer and "fake OTP" in reply.text


def test_news_wording_and_failed_link_message():
    news = ReplyService().compose(
        outcome(Verdict.NOTHING_BAD_FOUND, (), is_news=True, kind=ItemKind.TEXT), "en"
    )
    assert "no fact-check" in news.text
    failed = ReplyService().compose(outcome(Verdict.NOT_SURE, (), failed_checks=("link",)), "en")
    assert "could not open" in failed.text


def test_never_says_safe_in_any_template():
    for verdict in Verdict:
        for lang in ("en", "hi", "pa", "hinglish"):
            text = ReplyService().compose(outcome(verdict), lang).text.lower()
            assert " safe" not in text and "सुरक्षित" not in text


def test_speaker_failure_gives_text_only():
    class Broken:
        def speak(self, text, language):
            raise RuntimeError("polly down")

    assert ReplyService(speaker=Broken()).compose(outcome(), "en").audio is None


def test_trusted_fact_check_false_uses_news_false_wording_but_keeps_verdict():
    from redflagged.application import wording
    from redflagged.application.reply import Outcome, ReplyService
    from redflagged.domain.items import ItemKind
    from redflagged.domain.verdict import Verdict

    outcome = Outcome(
        job_id="j",
        kind=ItemKind.TEXT,
        verdict=Verdict.NOT_SURE,
        reasons=("Fact-checkers (BOOM) say this is false",),
        rules_version="r",
        model_version="m",
        checked_at=0,
        is_news=True,
        fact_checked_false=True,
    )
    reply = ReplyService().compose(outcome, "en")
    assert reply.text.startswith(wording.headline(Verdict.DANGER, "en", news=True))
    assert "1930" not in reply.text  # helpline only on a real Danger verdict
    assert Outcome.from_dict(outcome.to_dict()) == outcome
