"""Sends each key to the right bucket by prefix: incoming/ (24 h), evidence/ (7 days), photo-index/."""

from __future__ import annotations

from collections.abc import Mapping

from redflagged.application.ports import BlobStore


class RoutedBlobStore:
    def __init__(self, routes: Mapping[str, BlobStore], default: BlobStore) -> None:
        self.routes = dict(routes)
        self.default = default

    def _for(self, key: str) -> BlobStore:
        for prefix, store in self.routes.items():
            if key.startswith(prefix):
                return store
        return self.default

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self._for(key).put(key, data, content_type)

    def get(self, key: str) -> bytes:
        return self._for(key).get(key)

    def delete(self, key: str) -> None:
        self._for(key).delete(key)

    def presign_get(self, key: str, seconds: int = 600) -> str:
        return self._for(key).presign_get(key, seconds)

    def presign_put(self, key: str, seconds: int = 900, content_type: str | None = None) -> str:
        return self._for(key).presign_put(key, seconds, content_type)
