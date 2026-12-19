"""Privacy notes, translated reasons, reply language and AWS AI wiring."""

from redflagged.application.language import pick_language
from redflagged.application.ports import PersonalData
from redflagged.application.privacy import find_personal_data
from redflagged.application.redaction import redact
from redflagged.application.reply import Outcome, ReplyService, translation_is_acceptable
from redflagged.application.screenshot import FirstUsefulReader
from redflagged.domain.items import ItemKind
from redflagged.domain.verdict import Verdict

REASON = "The message asks for your OTP. Banks and officials never ask for it"


def outcome(**kw):
    base = dict(
        job_id="j",
        kind=ItemKind.TEXT,
        verdict=Verdict.NOT_SURE,
        reasons=(REASON,),
        rules_version="r",
        model_version="m",
        checked_at=0,
    )
    return Outcome(**{**base, **kw})


def test_privacy_rules_find_sensitive_data_only():
    assert find_personal_data("Your OTP is 482913. Card 4111 1111 1111 1111") == ("otp", "card")
    assert find_personal_data("Aadhaar 2345 6789 0124 PAN ABCDE1234F") == ("aadhaar", "pan")
    assert find_personal_data("Aadhaar 2345 6789 0125") == ()  # fails the Aadhaar checksum
    assert find_personal_data("Call 9876543210 or mail a@b.com") == ()  # not reported
    assert find_personal_data("Card 1234 5678 9012 3456") == ()  # fails the card checksum
    assert find_personal_data("") == ()


def test_privacy_finder_adds_and_failures_are_ignored():
    class Finder:
        def find(self, text):
            return [PersonalData("bank_account", 0, 4), PersonalData("name", 5, 9)]

    class Broken:
        def find(self, text):
            raise RuntimeError("AccessDenied")

    assert find_personal_data("acct something", Finder()) == ("bank_account",)
    assert find_personal_data("Your OTP is 482913", Broken()) == ("otp",)


def test_privacy_notes_show_under_the_answer_without_changing_it():
    plain = ReplyService().compose(outcome(), "en", speak=False).text
    noted = ReplyService().compose(outcome(privacy_notes=("otp",)), "hi", speak=False).text
    assert "🔒" not in plain
    assert "🔒 इसमें OTP है" in noted
    assert noted.startswith("⚠️")
    round_trip = Outcome.from_dict(outcome(privacy_notes=("card",)).to_dict())
    assert round_trip.privacy_notes == ("card",)
    assert (
        Outcome.from_dict(
            {k: v for k, v in outcome().to_dict().items() if k != "privacy_notes"}
        ).privacy_notes
        == ()
    )


class Translator:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []

    def translate(self, text, target):
        self.calls.append(target)
        if self.error:
            raise self.error
        return self.answer


def test_reasons_are_translated_for_hindi_and_punjabi_only():
    translator = Translator("संदेश आपका OTP माँगता है")
    hindi = ReplyService(translator=translator).compose(outcome(), "hi", speak=False).text
    assert "• संदेश आपका OTP माँगता है" in hindi
    ReplyService(translator=translator).compose(outcome(), "hinglish", speak=False)
    assert translator.calls == ["hi"]


def test_bad_or_failed_translation_falls_back_to_english():
    for translator in (
        Translator("यह सुरक्षित है"),
        Translator("देखें https://evil.example"),
        Translator(error=RuntimeError()),
    ):
        text = ReplyService(translator=translator).compose(outcome(), "hi", speak=False).text
        assert f"• {REASON}" in text
        assert "सुरक्षित" not in text and "evil.example" not in text


def test_translation_guard():
    assert translation_is_acceptable("Looks like sbi.co.in", "sbi.co.in जैसा दिखता है")
    assert not translation_is_acceptable("x", "")
    assert not translation_is_acceptable("x", "safe")


def test_language_pick_script_hinglish_then_detector():
    class Detector:
        def __init__(self, code=None, error=None):
            self.code, self.error = code, error

        def detect(self, text):
            if self.error:
                raise self.error
            return self.code

    assert pick_language("आपका खाता बंद हो जाएगा") == "hi"
    assert pick_language("ਤੁਹਾਡਾ ਖਾਤਾ ਬੰਦ ਹੋ ਜਾਵੇਗਾ") == "pa"
    assert pick_language("Aapka account band ho jayega, abhi OTP batao") == "hinglish"
    assert pick_language("Your account is blocked", Detector("en"), default="hi") == "en"
    assert pick_language("Bonjour", Detector("fr"), default="hi") == "hi"
    assert pick_language("Your account", Detector(error=RuntimeError()), default="pa") == "pa"
    assert pick_language("", Detector("hi")) == "en"


def test_redaction_uses_the_finder_for_names_and_survives_its_failure():
    class Finder:
        def find(self, text):
            start = text.index("Rahul")
            return [PersonalData("name", start, start + 5)]

    class Broken:
        def find(self, text):
            raise RuntimeError("no creds")

    assert redact("Rahul, your OTP is 482913", Finder()) == "<NAME>, your OTP is <CODE>"
    assert redact("Rahul, your OTP is 482913", Broken()) == "Rahul, your OTP is <CODE>"


def test_first_useful_reader_falls_through():
    class Reader:
        def __init__(self, text=None, error=None):
            self.text, self.error = text, error

        def read(self, image):
            if self.error:
                raise self.error
            return self.text

    assert (
        FirstUsefulReader([Reader(error=RuntimeError()), Reader("one two three")]).read(b"")
        == "one two three"
    )
    assert FirstUsefulReader([Reader("ab"), Reader("abcd")]).read(b"") == "abcd"


def test_aws_ai_wiring_follows_the_switches():
    from redflagged.bootstrap import aws_ai_services
    from redflagged.config import Settings

    made = []

    def client(name):
        made.append(name)
        return object()

    all_on = aws_ai_services(Settings(malware_scan_enabled=True), client, malware_bucket="incoming")
    assert all(
        getattr(all_on, f) is not None
        for f in ("image_text", "language", "personal_data", "translator", "faces", "malware")
    )
    assert set(made) == {"textract", "comprehend", "translate", "rekognition", "s3"}

    made.clear()
    off = Settings(
        textract_enabled=False,
        comprehend_enabled=False,
        translate_enabled=False,
        rekognition_enabled=False,
        malware_scan_enabled=False,
    )
    none = aws_ai_services(off, client, malware_bucket="incoming")
    assert made == [] and none.faces is None and none.malware is None
    # malware scanning needs a bucket: never on for local files
    assert aws_ai_services(Settings(malware_scan_enabled=True), client).malware is None


def test_local_app_without_aws_ai_routes_no_optional_checks(tmp_path):
    from tests.helpers import make_app

    app = make_app(tmp_path)
    assert app.service.optional_checks == frozenset()
    assert app.language_detector is None
