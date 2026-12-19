"""Optional checks (celebrity faces, malware scan): routed only when switched on; their rules."""

from redflagged.adapters.local_blobs import LocalBlobStore
from redflagged.application.checks.celebrity import CelebEndorsementCheck
from redflagged.application.checks.malware import MalwareScanCheck
from redflagged.application.ports import FamousFace, TransientError
from redflagged.domain.evidence import Strength
from redflagged.domain.items import OPTIONAL_CHECKS, CheckName, Item, ItemKind, checks_for
from redflagged.domain.verdict import Verdict, decide

PHOTO = Item(
    kind=ItemKind.PHOTO, blob_key="incoming/p.png", text="Invest Rs 10,000 and earn 10x profit daily"
)
APP = Item(kind=ItemKind.APP, blob_key="incoming/a.apk", filename="a.apk")


def test_optional_checks_are_never_routed_unless_enabled():
    for item in (PHOTO, APP, Item(kind=ItemKind.TOOL, blob_key="incoming/t.zip")):
        assert not set(checks_for(item)) & OPTIONAL_CHECKS
    assert CheckName.CELEB_ENDORSEMENT in checks_for(PHOTO, OPTIONAL_CHECKS)
    assert CheckName.MALWARE_SCAN in checks_for(APP, OPTIONAL_CHECKS)
    assert CheckName.MALWARE_SCAN not in checks_for(PHOTO, OPTIONAL_CHECKS)
    assert CheckName.CELEB_ENDORSEMENT not in checks_for(APP, OPTIONAL_CHECKS)
    # the core routing is unchanged
    assert checks_for(APP, OPTIONAL_CHECKS)[:2] == checks_for(APP)


class Faces:
    def __init__(self, faces=(), error=None):
        self.faces, self.error, self.calls = list(faces), error, 0

    def famous_faces(self, image):
        self.calls += 1
        if self.error:
            raise self.error
        return self.faces


def celeb(tmp_path, faces, item=PHOTO):
    blobs = LocalBlobStore(tmp_path)
    blobs.put("incoming/p.png", b"img")
    return CelebEndorsementCheck(blobs, faces).run(item)


def test_famous_face_with_a_money_offer_is_strong(tmp_path):
    result = celeb(tmp_path, Faces([FamousFace("Famous Person", 98.0)]))
    assert result.completed
    assert [e.strength for e in result.evidence] == [Strength.STRONG]
    assert "Famous Person" in result.evidence[0].reason


def test_famous_face_alone_or_unsure_face_is_nothing(tmp_path):
    no_offer = Item(kind=ItemKind.PHOTO, blob_key="incoming/p.png", text="Happy Diwali to everyone")
    faces = Faces([FamousFace("Famous Person", 99.0)])
    result = celeb(tmp_path, faces, no_offer)
    assert result.completed and not result.evidence
    assert faces.calls == 0  # no money offer: the face service is not even asked
    assert not celeb(tmp_path, Faces([FamousFace("Lookalike", 60.0)])).evidence


def test_hindi_money_words_count(tmp_path):
    hindi = Item(kind=ItemKind.PHOTO, blob_key="incoming/p.png", text="इस योजना में निवेश करें, रोज़ कमाई")
    assert celeb(tmp_path, Faces([FamousFace("Famous Person", 97.0)]), hindi).evidence


def test_face_service_failure_is_a_failed_check(tmp_path):
    result = celeb(tmp_path, Faces(error=RuntimeError("AccessDenied")))
    assert not result.completed
    assert decide([result]) is Verdict.NOT_SURE


class Scanner:
    def __init__(self, answers):
        self.answers = list(answers)

    def status(self, key):
        answer = self.answers.pop(0) if self.answers else None
        if isinstance(answer, Exception):
            raise answer
        return answer


def scan(answers, wait=10):
    clock = {"t": 0.0}

    def sleep(seconds):
        clock["t"] += seconds

    check = MalwareScanCheck(
        Scanner(answers), wait_seconds=wait, poll_seconds=3, sleep=sleep, clock=lambda: clock["t"]
    )
    return check.run(APP)


def test_malware_found_is_proof():
    result = scan([None, "THREATS_FOUND"])
    assert [e.strength for e in result.evidence] == [Strength.PROOF]
    assert decide([result]) is Verdict.DANGER


def test_clean_scan_adds_nothing_and_never_says_safe():
    result = scan(["NO_THREATS_FOUND"])
    assert result.completed and not result.evidence


def test_scan_that_cannot_finish_fails_the_check():
    for answers in (
        [None, None, None, None, None, None],
        ["UNSUPPORTED"],
        ["FAILED"],
        [RuntimeError("AccessDenied")],
    ):
        result = scan(answers)
        assert not result.completed, answers
        assert decide([result]) is Verdict.NOT_SURE


def test_temporary_errors_keep_waiting():
    assert scan([TransientError("s3"), "THREATS_FOUND"]).evidence


def test_service_routes_optional_checks_only_when_built(tmp_path):
    from redflagged.bootstrap import enabled_optional_checks

    assert enabled_optional_checks({}) == frozenset()
    assert enabled_optional_checks({CheckName.MALWARE_SCAN: object()}) == {CheckName.MALWARE_SCAN}
