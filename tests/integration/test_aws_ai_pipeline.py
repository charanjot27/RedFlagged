"""Optional Amazon AI pieces through the whole local pipeline, with fakes for the services."""

from redflagged.application.checks.celebrity import CelebEndorsementCheck
from redflagged.application.ports import FamousFace
from redflagged.domain.items import CheckName, Item, ItemKind
from tests.helpers import make_app

OFFER = "Invest Rs 5000 with Famous Person, guaranteed 10x profit. Your OTP is 482913, share it to join."


class Faces:
    def famous_faces(self, image):
        return [FamousFace("Famous Person", 99.0)]


def test_celebrity_offer_and_privacy_note_end_to_end(tmp_path):
    app = make_app(tmp_path)
    app.manager.checks[CheckName.CELEB_ENDORSEMENT] = CelebEndorsementCheck(app.blobs, Faces())
    app.service.optional_checks = frozenset({CheckName.CELEB_ENDORSEMENT})
    app.blobs.put("incoming/p.png", b"not really a picture")
    item = Item(kind=ItemKind.PHOTO, blob_key="incoming/p.png", caption=OFFER)

    sub = app.service.submit(item, "fp-celeb", None)
    result = app.service.result(sub.job_id)
    checks = {e["check"]: e for e in result["evidence"]}

    assert checks["celeb_endorsement"]["evidence"][0]["strength"] == "STRONG"
    assert "otp" in result["outcome"]["privacy_notes"]
    reply = app.service.reply.compose(_outcome(result), "en", speak=False)
    assert "🔒 This contains an OTP" in reply.text
    assert "safe" not in reply.text.lower()


def test_without_the_service_the_photo_is_never_sent_to_that_check(tmp_path):
    app = make_app(tmp_path)
    app.blobs.put("incoming/p.png", b"x")
    sub = app.service.submit(
        Item(kind=ItemKind.PHOTO, blob_key="incoming/p.png", caption=OFFER), "fp-2", None
    )
    names = {e["check"] for e in app.service.result(sub.job_id)["evidence"]}
    assert "celeb_endorsement" not in names


def _outcome(result):
    from redflagged.application.reply import Outcome

    return Outcome.from_dict(result["outcome"])
