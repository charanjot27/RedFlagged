"""Component 8: deepfake check. A score starts as a CLUE.

On real-world fakes the best open-source detector in Deepfake-Eval-2024
(https://arxiv.org/abs/2503.02857) scored about 0.58 AUC, where 0.5 is guessing. So a detector's
score is a clue unless *your own* detector has passed *your own* test set of WhatsApp-compressed
forwards with very few false alarms (then set ``trusted=True``). No detector means Not sure.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from redflagged.application.checks.base import timed
from redflagged.application.media import MediaError, VideoTools, default_video_tools
from redflagged.application.ports import BlobStore, DeepfakeDetector, TransientError
from redflagged.domain.evidence import CheckResult, Evidence, Strength
from redflagged.domain.items import CheckName, Item

log = logging.getLogger(__name__)

MODALITY_REASONS = {
    "picture": "The faces in this video show signs of being made by AI",
    "voice": "The voice in this video shows signs of being made by AI",
    "lips": "The lip movement does not match the voice",
}


@dataclass
class DeepfakeCheck:
    blobs: BlobStore
    detector: DeepfakeDetector | None
    trusted: bool = False
    threshold: float = 0.7
    frames: int = 8
    media: VideoTools = field(default_factory=default_video_tools)
    name: CheckName = CheckName.DEEPFAKE

    def run(self, item: Item) -> CheckResult:
        return timed(self.name, lambda: self._run(item))

    def _run(self, item: Item) -> CheckResult:
        if self.detector is None:
            return CheckResult.failed(self.name.value, "no deepfake detector configured")
        if not item.blob_key:
            return CheckResult.failed(self.name.value, "no video attached")
        video = self.blobs.get(item.blob_key)
        try:
            frames = self.media.frames(video, count=self.frames)
            audio = self.media.audio(video)
        except MediaError as exc:
            return CheckResult.failed(self.name.value, str(exc))
        try:
            scores = self.detector.score(frames, audio)
        except TransientError:
            raise
        except Exception as exc:
            log.exception("deepfake detector failed")
            return CheckResult.failed(self.name.value, f"detector failed: {type(exc).__name__}")

        strength = Strength.STRONG if self.trusted else Strength.CLUE
        evidence = tuple(
            Evidence(
                check=self.name.value,
                strength=strength,
                reason=MODALITY_REASONS.get(modality, f"The {modality} shows signs of being made by AI"),
                details={
                    "score": round(score, 3),
                    "detector": self.detector.version,
                    "trusted": self.trusted,
                },
            )
            for modality, score in sorted(scores.items())
            if score >= self.threshold
        )
        return CheckResult(check=self.name.value, completed=True, evidence=evidence)
