import shutil
import subprocess

import pytest

from redflagged.adapters.local_blobs import LocalBlobStore
from redflagged.application.checks.deepfake import DeepfakeCheck
from redflagged.domain.evidence import Strength
from redflagged.domain.items import Item, ItemKind
from redflagged.domain.verdict import Verdict, decide

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


@pytest.fixture
def video(tmp_path):
    out = tmp_path / "v.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=2:size=160x120:rate=10",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-shortest",
            "-pix_fmt",
            "yuv420p",
            str(out),
        ],
        check=True,
    )
    blobs = LocalBlobStore(tmp_path / "blobs")
    blobs.put("incoming/v.mp4", out.read_bytes())
    return blobs, Item(kind=ItemKind.VIDEO, blob_key="incoming/v.mp4")


class Detector:
    version = "test-detector"

    def __init__(self, scores):
        self.scores = scores
        self.calls = []

    def score(self, frames, audio):
        self.calls.append((len(frames), audio is not None))
        return self.scores


def test_no_detector_is_not_sure(video):
    blobs, item = video
    result = DeepfakeCheck(blobs, None).run(item)
    assert not result.completed
    assert decide([result]) is Verdict.NOT_SURE


def test_high_score_is_only_a_clue_by_default(video):
    blobs, item = video
    detector = Detector({"picture": 0.95, "voice": 0.2})
    result = DeepfakeCheck(blobs, detector).run(item)
    assert result.completed, result.error
    assert [e.strength for e in result.evidence] == [Strength.CLUE]
    assert detector.calls and detector.calls[0][0] >= 1 and detector.calls[0][1]


def test_trusted_detector_gives_strong(video):
    blobs, item = video
    result = DeepfakeCheck(blobs, Detector({"lips": 0.9}), trusted=True).run(item)
    assert result.completed, result.error
    assert result.evidence[0].strength is Strength.STRONG


def test_detector_error_fails(video):
    blobs, item = video

    class Broken:
        version = "b"

        def score(self, frames, audio):
            raise RuntimeError("boom")

    assert not DeepfakeCheck(blobs, Broken()).run(item).completed
