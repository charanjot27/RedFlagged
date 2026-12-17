import pytest

from redflagged.adapters.local_blobs import LocalBlobStore
from redflagged.adapters.photo_index import JsonPhotoIndex
from redflagged.application.checks.photo import CheapfakeCheck, MorphCheck
from redflagged.domain.evidence import Strength
from redflagged.domain.items import Item, ItemKind
from redflagged.domain.verdict import Verdict, decide
from tests.unit.photo_helpers import edited, jpeg, scene


@pytest.fixture
def setup(tmp_path):
    blobs = LocalBlobStore(tmp_path)
    index = JsonPhotoIndex(blobs)
    original = scene(7)
    index.add(jpeg(original), date="2019-08-14", place="Kerala", source_url="https://www.altnews.in/x")
    return blobs, index, original


def photo(blobs, data, caption):
    blobs.put("incoming/p.jpg", data)
    return Item(kind=ItemKind.PHOTO, blob_key="incoming/p.jpg", caption=caption, extra={"job_id": "job_t"})


def test_old_photo_with_new_story_is_strong(setup):
    blobs, index, original = setup
    item = photo(blobs, jpeg(original, quality=40, scale=0.7), "Flood today in Delhi, share!")
    result = CheapfakeCheck(blobs, index).run(item)
    [ev] = result.evidence
    assert ev.strength is Strength.STRONG
    assert "2019-08-14" in ev.reason and "Kerala" in ev.reason
    assert ev.details["source_url"] == "https://www.altnews.in/x"


def test_match_without_conflict_is_a_clue(setup):
    blobs, index, original = setup
    result = CheapfakeCheck(blobs, index).run(photo(blobs, jpeg(original), "Kerala floods 2019"))
    assert [e.strength for e in result.evidence] == [Strength.CLUE]


def test_unknown_photo_is_not_sure_never_genuine(setup):
    blobs, index, _ = setup
    results = [
        CheapfakeCheck(blobs, index).run(photo(blobs, jpeg(scene(99)), "today")),
        MorphCheck(blobs, index).run(photo(blobs, jpeg(scene(99)), "today")),
    ]
    assert results[0].evidence[0].reason == "We have no earlier record of this photo"
    assert results[1].completed and not results[1].evidence  # without an original we do not guess
    assert decide(results) is Verdict.NOT_SURE


def test_edited_copy_is_marked_as_morphed(setup):
    blobs, index, original = setup
    item = photo(blobs, jpeg(edited(original), quality=60), "")
    result = MorphCheck(blobs, index).run(item)
    [ev] = result.evidence
    assert ev.strength is Strength.STRONG
    assert result.artifacts["diff"] == "evidence/job_t-diff.png"
    assert blobs.get("evidence/job_t-diff.png").startswith(b"\x89PNG")


def test_unedited_copy_is_not_morphed(setup):
    blobs, index, original = setup
    result = MorphCheck(blobs, index).run(photo(blobs, jpeg(original, quality=35), ""))
    assert result.completed and not result.evidence


def test_old_photo_story_plus_edit_is_danger(setup):
    blobs, index, original = setup
    item = photo(blobs, jpeg(edited(original), quality=70), "Taken today in Delhi")
    results = [
        CheapfakeCheck(blobs, index, max_hamming=12, min_similarity=0.6).run(item),
        MorphCheck(blobs, index).run(item),
    ]
    assert decide(results) is Verdict.DANGER


def test_unreadable_photo_fails(setup):
    blobs, index, _ = setup
    result = CheapfakeCheck(blobs, index).run(photo(blobs, b"junk", ""))
    assert not result.completed


def test_index_persists(setup, tmp_path):
    blobs, _, _ = setup
    assert len(JsonPhotoIndex(blobs).candidates("0" * 16, None)) == 1
