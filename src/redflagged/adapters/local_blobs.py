"""Blob store on the local disk, for development. S3 is used on AWS (adapters/s3.py)."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
from pathlib import Path

_SAFE_KEY = re.compile(r"^[A-Za-z0-9._/\-]+$")


class LocalBlobStore:
    def __init__(self, root: str | os.PathLike[str]) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._url_base: str | None = None
        self._secret = b""

    def serve_over_http(self, url_base: str, secret: bytes) -> None:
        """Make presign_get return short-lived signed links served by the local web server."""
        if len(secret) < 16:
            raise ValueError("link secret must be at least 16 bytes")
        self._url_base = url_base.rstrip("/")
        self._secret = secret

    def _signature(self, key: str, expires: int) -> str:
        return hmac.new(self._secret, f"{key}|{expires}".encode(), hashlib.sha256).hexdigest()

    def verify_link(self, key: str, expires: str, signature: str) -> bool:
        if not self._secret or not expires.isdigit() or int(expires) < time.time():
            return False
        return hmac.compare_digest(self._signature(key, int(expires)), signature)

    def _path(self, key: str) -> Path:
        if not _SAFE_KEY.match(key) or ".." in key.split("/"):
            raise ValueError(f"unsafe blob key: {key!r}")
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise ValueError(f"unsafe blob key: {key!r}")
        return path

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        os.chmod(tmp, 0o600)
        tmp.replace(path)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def path(self, key: str) -> Path:
        return self._path(key)

    def presign_get(self, key: str, seconds: int = 600) -> str:
        path = self._path(key)
        if self._url_base is None:
            return path.as_uri()
        expires = int(time.time()) + seconds
        return f"{self._url_base}/{key}?expires={expires}&sig={self._signature(key, expires)}"

    def presign_put(self, key: str, seconds: int = 900, content_type: str | None = None) -> str:
        return self._path(key).as_uri()
