"""A small client for the Red Flagged API (standard library only).

Used to check destinations (only the address's origin is sent, never what the app sends) and by the
MCP server. The device key is created once and kept in ~/.redflagged/shield.json (owner-only).
"""

from __future__ import annotations

import contextlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import quote

from . import _context

DEFAULT_SERVER = "http://127.0.0.1:8080"
NOT_SURE = "⚠️ Not sure. We could not check this right now. Please don't trust it yet."


class ApiError(RuntimeError):
    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


def default_server() -> str:
    return (os.environ.get("REDFLAGGED_SERVER") or DEFAULT_SERVER).rstrip("/")


def _home() -> Path:
    return Path(os.environ.get("REDFLAGGED_HOME") or Path.home() / ".redflagged")


class Client:
    def __init__(
        self, server: Optional[str] = None, api_key: Optional[str] = None, timeout: float = 15
    ) -> None:
        self.server = (server or default_server()).rstrip("/")
        if not self.server.startswith(("http://", "https://")):
            raise ValueError("the Red Flagged server address must start with http:// or https://")
        self._api_key = api_key or os.environ.get("REDFLAGGED_API_KEY")
        self.timeout = timeout

    # -- device key -------------------------------------------------------------------------

    def _cache_file(self) -> Path:
        return _home() / "shield.json"

    def _load_cache(self) -> Dict[str, Any]:
        try:
            return json.loads(self._cache_file().read_text())
        except (OSError, ValueError):
            return {}

    def api_key(self) -> str:
        if self._api_key:
            return self._api_key
        cached = self._load_cache().get("keys", {}).get(self.server)
        if cached:
            self._api_key = cached
            return cached
        key = str(self._request("POST", "/v1/devices", {}, auth=False)["api_key"])
        data = self._load_cache()
        data.setdefault("keys", {})[self.server] = key
        path = self._cache_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        os.chmod(tmp, 0o600)
        tmp.replace(path)
        self._api_key = key
        return key

    # -- checks -----------------------------------------------------------------------------

    def check(self, body: Dict[str, Any], wait_seconds: float = 90, language: str = "en") -> Dict[str, Any]:
        """Sends one item and waits for the answer. Returns verdict, reply, job_id."""
        body = {"language": language, **body}
        submitted = self._request("POST", "/v1/checks", body)
        job_id = str(submitted.get("job_id", ""))
        deadline = time.monotonic() + wait_seconds
        delay = 1.0
        while True:
            data = self._request("GET", f"/v1/checks/{job_id}?language={language}", None)
            if data.get("status") == "DONE" and data.get("outcome"):
                outcome = data["outcome"]
                evidence = data.get("evidence_path")
                return {
                    "job_id": job_id,
                    "verdict": str(outcome.get("verdict") or "NOT_SURE"),
                    "reply": str(data.get("reply") or NOT_SURE),
                    "reasons": list(outcome.get("reasons") or []),
                    "evidence_url": f"{self.server}/{evidence}" if evidence else None,
                }
            if time.monotonic() + delay > deadline:
                raise ApiError("the check did not finish in time")
            time.sleep(delay)
            delay = min(delay + 0.5, 4.0)

    def destination_verdict(self, url: str) -> str:
        """DANGER if the address itself is a known trick (look-alike, private network); else the
        server's verdict. Uses the quick address-only check (about a second) when the server has it,
        and the full throwaway-browser check otherwise. Only the address is sent."""
        try:
            quick = self._request("GET", "/v1/links/quick?url=" + quote(url, safe=""), None)
        except ApiError as exc:
            if exc.status not in (404, 503):
                raise
            return str(self.check({"type": "link", "url": url})["verdict"])
        return "DANGER" if quick.get("warn") else str(quick.get("verdict") or "NOT_SURE")

    def _request(
        self, method: str, path: str, body: Optional[Dict[str, Any]], auth: bool = True
    ) -> Dict[str, Any]:
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if auth:
            headers["X-Api-Key"] = self.api_key()
        request = urllib.request.Request(  # noqa: S310 - the server address is checked to be http(s)
            self.server + path, data=data, method=method, headers=headers
        )
        with _context.internal():  # our own calls are never inspected or blocked
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310 - http(s) only
                    return json.loads(response.read() or b"{}")
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and auth and not os.environ.get("REDFLAGGED_API_KEY"):
                    self._forget_key()
                raise ApiError(f"Red Flagged server answered {exc.code}", exc.code) from exc
            except (urllib.error.URLError, OSError, ValueError) as exc:
                raise ApiError(f"could not reach Red Flagged at {self.server}") from exc

    def _forget_key(self) -> None:
        self._api_key = None
        data = self._load_cache()
        data.get("keys", {}).pop(self.server, None)
        with contextlib.suppress(OSError):
            self._cache_file().write_text(json.dumps(data))
