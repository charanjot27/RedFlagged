"""Components 6 (cheapfake) and 7 (morphed photo).

Cheapfake: a real photo with a false story. We look for an earlier, fact-checked copy and compare
its date and place with the new caption. No match means Not sure, never "genuine".

Morph: when we hold the original, line the two up and mark what changed. Without an original we
do not guess. A near match is always re-checked; an old Danger is never reused for it.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from redflagged.application.checks.base import timed
from redflagged.application.media import MediaError, PictureTools, default_picture_tools
from redflagged.application.ports import BlobStore, ImageEmbedder, IndexedPhoto, PhotoIndex
from redflagged.application.text_signals import normalise
from redflagged.domain.evidence import CheckResult, Evidence, Strength
from redflagged.domain.items import CheckName, Item, ItemKind

log = logging.getLogger(__name__)

_RECENT_WORDS = re.compile(
    r"(?i)(\btoday\b|\byesterday\b|\bjust now\b|\bthis morning\b|\btonight\b|\blive\b|\bright now\b|\bnow\b|"
    r"\baaj\b|\babhi\b|\bkal raat\b|आज|अभी|कल\s*रात|ਅੱਜ|ਹੁਣੇ|ਹੁਣ)"
)
_YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")


def _caption(item: Item) -> str:
    return normalise(" ".join(t for t in (item.caption, item.text) if t))


def _year(date: str) -> int | None:
    match = _YEAR.search(date or "")
    return int(match.group(1)) if match else None


def story_conflict(caption: str, photo: IndexedPhoto, now: datetime) -> str | None:
    """Why the caption cannot be true of the indexed photo, or None if we see no conflict."""
    original_year = _year(photo.date)
    if original_year is not None:
        if _RECENT_WORDS.search(caption) and original_year < now.year:
            return "the message says it is recent"
        claimed = [int(y) for y in _YEAR.findall(caption)]
        if claimed and all(y > original_year for y in claimed):
            return f"the message says {claimed[0]}"
    place = photo.place.strip().casefold()
    if place:
        places = [p.strip() for p in re.split(r"[,/]", place) if p.strip()]
        mentioned = _mentioned_place(caption)
        if mentioned and not any(p in caption.casefold() for p in places):
            return f"the message says {mentioned}"
    return None


_PLACE_AFTER = re.compile(r"(?i)\b(?:in|at|from|near)\s+([A-Z][a-zA-Z]+(?:\s[A-Z][a-zA-Z]+)?)")


def _mentioned_place(caption: str) -> str | None:
    match = _PLACE_AFTER.search(caption)
    return match.group(1) if match else None


def load_suspect(blobs: BlobStore, item: Item, media: PictureTools) -> Any:
    if not item.blob_key:
        raise MediaError("no picture attached")
    data = blobs.get(item.blob_key)
    if item.kind is ItemKind.VIDEO:
        data = media.first_frame(data)
    return media.load(data)


@dataclass(frozen=True)
class Match:
    photo: IndexedPhoto
    original: Any
    score: float


def find_original(
    index: PhotoIndex,
    suspect: Any,
    media: PictureTools,
    embedder: ImageEmbedder | None,
    max_hamming: int,
    min_similarity: float,
) -> Match | None:
    suspect_hash = media.phash(suspect)
    vector = None
    if embedder is not None:
        try:
            vector = embedder.embed(media.to_jpeg(suspect))
        except Exception:
            log.exception("image embedder failed; using pHash only")
    for photo in index.candidates(suspect_hash, vector, limit=5):
        if vector is None and media.hamming(suspect_hash, photo.phash) > max_hamming:
            continue
        try:
            original = media.load(index.image(photo))
        except Exception:
            log.warning("could not load indexed photo %s", photo.photo_id)
            continue
        score = media.similarity(original, suspect)
        if score >= min_similarity:  # confirm by comparing the two pictures directly
            return Match(photo=photo, original=original, score=score)
    return None


@dataclass
class CheapfakeCheck:
    blobs: BlobStore
    index: PhotoIndex
    embedder: ImageEmbedder | None = None
    max_hamming: int = 10
    min_similarity: float = 0.85
    media: PictureTools = field(default_factory=default_picture_tools)
    name: CheckName = CheckName.CHEAPFAKE

    def run(self, item: Item) -> CheckResult:
        return timed(self.name, lambda: self._run(item))

    def _run(self, item: Item) -> CheckResult:
        try:
            suspect = load_suspect(self.blobs, item, self.media)
        except MediaError as exc:
            return CheckResult.failed(self.name.value, str(exc))
        match = find_original(
            self.index, suspect, self.media, self.embedder, self.max_hamming, self.min_similarity
        )
        if match is None:
            return self._one(Strength.CLUE, "We have no earlier record of this photo", {})
        photo = match.photo
        details = {
            "source_url": photo.source_url,
            "date": photo.date,
            "place": photo.place,
            "similarity": round(match.score, 3),
            "photo_id": photo.photo_id,
        }
        conflict = story_conflict(_caption(item), photo, datetime.now(UTC))
        if conflict:
            where = f", {photo.place}" if photo.place else ""
            return self._one(
                Strength.STRONG,
                f"This photo is from {photo.date}{where}, not new: {conflict}",
                {**details, "conflict": conflict},
            )
        return self._one(Strength.CLUE, f"This photo was published before ({photo.date})", details)

    def _one(self, strength: Strength, reason: str, details: dict[str, object]) -> CheckResult:
        ev = Evidence(check=self.name.value, strength=strength, reason=reason, details=details)
        return CheckResult(check=self.name.value, completed=True, evidence=(ev,))


@dataclass
class MorphCheck:
    blobs: BlobStore
    index: PhotoIndex
    threshold: float = 0.02
    max_hamming: int = 12
    min_similarity: float = 0.6
    media: PictureTools = field(default_factory=default_picture_tools)
    name: CheckName = CheckName.MORPH

    def run(self, item: Item) -> CheckResult:
        return timed(self.name, lambda: self._run(item))

    def _run(self, item: Item) -> CheckResult:
        try:
            suspect = load_suspect(self.blobs, item, self.media)
        except MediaError as exc:
            return CheckResult.failed(self.name.value, str(exc))
        match = find_original(self.index, suspect, self.media, None, self.max_hamming, self.min_similarity)
        if match is None:
            return CheckResult(check=self.name.value, completed=True)  # without an original, do not guess
        regions = self.media.changed_regions(match.original, suspect)
        if regions.fraction <= self.threshold:
            return CheckResult(check=self.name.value, completed=True)
        key = f"evidence/{item.extra.get('job_id', 'local')}-diff.png"
        self.blobs.put(key, regions.diff_png, "image/png")
        ev = Evidence(
            check=self.name.value,
            strength=Strength.STRONG,
            reason=f"Parts of this photo were changed from the original ({match.photo.date})",
            details={
                "changed_fraction": round(regions.fraction, 4),
                "boxes": [list(b) for b in regions.boxes[:50]],
                "source_url": match.photo.source_url,
            },
        )
        return CheckResult(check=self.name.value, completed=True, evidence=(ev,), artifacts={"diff": key})
