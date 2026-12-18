"""Our collection of fact-checked photos: a JSON index plus the pictures, in the blob store.

Linear search over pHash (and CLIP vectors when present) is fine for thousands of photos. Move to
OpenSearch k-NN when the collection grows (see docs).
"""

from __future__ import annotations

import json
import math
import threading
import uuid
from collections.abc import Sequence
from dataclasses import asdict

from redflagged.adapters.image_tools import hamming, load_image, phash, to_jpeg
from redflagged.application.ports import BlobStore, IndexedPhoto


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class JsonPhotoIndex:
    def __init__(self, blobs: BlobStore, index_key: str = "photo-index/index.json") -> None:
        self.blobs = blobs
        self.index_key = index_key
        self._lock = threading.Lock()
        self._cache: list[IndexedPhoto] | None = None

    def _load(self) -> list[IndexedPhoto]:
        if self._cache is None:
            try:
                raw = json.loads(self.blobs.get(self.index_key))
            except (FileNotFoundError, KeyError):
                raw = []
            except Exception as exc:
                if type(exc).__name__ in {"NoSuchKey", "ClientError"}:
                    raw = []
                else:
                    raise
            self._cache = [
                IndexedPhoto(**{**entry, "vector": tuple(entry.get("vector") or ())}) for entry in raw
            ]
        return self._cache

    def candidates(self, phash: str, vector: Sequence[float] | None, limit: int = 5) -> list[IndexedPhoto]:
        with self._lock:
            photos = list(self._load())

        def rank(p: IndexedPhoto) -> tuple[float, int]:
            cos = _cosine(vector, p.vector) if vector and p.vector else 0.0
            return (-cos, hamming(phash, p.phash))

        return sorted(photos, key=rank)[:limit]

    def image(self, photo: IndexedPhoto) -> bytes:
        return self.blobs.get(photo.image_key)

    def add(
        self,
        image: bytes,
        date: str,
        place: str,
        source_url: str,
        caption: str = "",
        rating: str = "",
        vector: Sequence[float] = (),
    ) -> IndexedPhoto:
        picture = load_image(image)
        photo_id = uuid.uuid4().hex[:16]
        key = f"photo-index/images/{photo_id}.jpg"
        self.blobs.put(key, to_jpeg(picture), "image/jpeg")
        photo = IndexedPhoto(
            photo_id=photo_id,
            phash=phash(picture),
            image_key=key,
            date=date,
            place=place,
            source_url=source_url,
            caption=caption,
            rating=rating,
            vector=tuple(vector),
        )
        with self._lock:
            photos = [*self._load(), photo]
            payload = [{**asdict(p), "vector": list(p.vector)} for p in photos]
            self.blobs.put(
                self.index_key, json.dumps(payload, ensure_ascii=False).encode(), "application/json"
            )
            self._cache = photos
        return photo
