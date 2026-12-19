"""Local HTTP server: the paid API, the call-session endpoint and the static web pages.

For development only. On AWS the same handlers run behind API Gateway.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

from redflagged.adapters.local_blobs import LocalBlobStore
from redflagged.bootstrap import App
from redflagged.entrypoints import api, call_socket

log = logging.getLogger(__name__)

WEB_ROOT = Path(__file__).resolve().parents[3] / "web"
BLOB_PREFIX = "/local/blobs"
_ROUTES = [
    ("GET", re.compile(r"^/v1/health$"), "GET /v1/health"),
    ("POST", re.compile(r"^/v1/checks$"), "POST /v1/checks"),
    ("GET", re.compile(r"^/v1/checks/(?P<id>[A-Za-z0-9_\-]+)$"), "GET /v1/checks/{id}"),
    ("POST", re.compile(r"^/v1/checks/(?P<id>[A-Za-z0-9_\-]+)/feedback$"), "POST /v1/checks/{id}/feedback"),
    ("POST", re.compile(r"^/v1/calls/session$"), "POST /v1/calls/session"),
    ("POST", re.compile(r"^/v1/devices$"), "POST /v1/devices"),
    ("GET", re.compile(r"^/v1/links/quick$"), "GET /v1/links/quick"),
    ("POST", re.compile(r"^/v1/calls/protect$"), "POST /v1/calls/protect"),
    (
        "GET",
        re.compile(r"^/v1/calls/protect/(?P<id>call_[a-f0-9]+)/alerts$"),
        "GET /v1/calls/protect/{id}/alerts",
    ),
    ("GET", re.compile(r"^/v1/numbers/(?P<number>[0-9+]+)$"), "GET /v1/numbers/{number}"),
    ("POST", re.compile(r"^/v1/numbers/(?P<number>[0-9+]+)/report$"), "POST /v1/numbers/{number}/report"),
]
MAX_BODY = api.MAX_BODY_BYTES
_JSON = {"Content-Type": "application/json"}


def _error(status: int, message: str) -> bytes:
    """The same error shape as the API (docs/openapi.yaml)."""
    return json.dumps({"error": message, "code": api.ERROR_CODES.get(status, "error")}).encode()


_LONG_NUMBER = re.compile(r"(?<=/)\+?\d{6,}(?=/|$)")


def redact_path(path: str) -> str:
    """The path without its query string and without phone numbers (never log them)."""
    return _LONG_NUMBER.sub("<number>", path.split("?", 1)[0])


def make_handler(app: App, web_root: Path = WEB_ROOT) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "RedFlagged"

        def log_message(self, fmt: str, *args: Any) -> None:  # keep URLs and bodies out of logs
            log.info("%s %s", self.command, redact_path(self.path))

        def _send(self, status: int, body: bytes, headers: dict[str, str]) -> None:
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _api(self, method: str) -> bool:
            path = self.path.split("?", 1)[0]
            for m, pattern, route in _ROUTES:
                match = pattern.match(path)
                if m == method and match:
                    length = int(self.headers.get("Content-Length") or 0)
                    if length > MAX_BODY:
                        self._send(413, _error(413, "That is too big to check (the limit is 20 MB)."), _JSON)
                        return True
                    raw = self.rfile.read(length) if length else b""
                    query = dict(parse_qsl(self.path.split("?", 1)[1])) if "?" in self.path else {}
                    event = {
                        "routeKey": route,
                        "queryStringParameters": query,
                        "pathParameters": match.groupdict(),
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                        "body": base64.b64encode(raw).decode(),
                        "isBase64Encoded": True,
                        "requestContext": {"http": {"sourceIp": self.client_address[0]}},
                    }
                    result = api.handle(event, app, credentials=None)
                    body = str(result.get("body") or "").encode()
                    self._send(int(result["statusCode"]), body, dict(result.get("headers") or {}))
                    return True
            return False

        def _local_call(self) -> None:
            """Local stand-in for the /calls WebSocket: same token check, same CallGuard."""
            length = min(int(self.headers.get("Content-Length") or 0), 16 * 1024)
            try:
                data = json.loads(self.rfile.read(length) or b"{}")
                token = str(data.get("token") or "")
            except ValueError:
                self._send(400, b'{"error":"not json"}', {"Content-Type": "application/json"})
                return
            event = {
                "requestContext": {"routeKey": "$default", "connectionId": f"local-{token[:16]}"},
                "body": json.dumps({k: data.get(k) for k in ("sentence", "ts", "lang")}),
            }
            if app.store.get_call_state(f"local-{token[:16]}") is None:
                connect = {
                    "requestContext": {"routeKey": "$connect", "connectionId": f"local-{token[:16]}"},
                    "queryStringParameters": {"token": token},
                }
                if call_socket.handle(connect, app)["statusCode"] != 200:
                    self._send(401, b'{"error":"bad token"}', {"Content-Type": "application/json"})
                    return
            sent: list[bytes] = []

            class _Capture:
                def post_to_connection(self, ConnectionId: str, Data: bytes) -> None:
                    sent.append(Data)

            call_socket.handle(event, app, management=lambda _e: _Capture())
            self._send(200, sent[-1] if sent else b'{"level":"OK"}', {"Content-Type": "application/json"})

        def do_POST(self) -> None:
            if self.path.split("?", 1)[0] == "/local/calls/sentence":
                self._local_call()
                return
            if not self._api("POST"):
                self._send(404, _error(404, "There is nothing at this address."), _JSON)

        def do_GET(self) -> None:
            if self._api("GET"):
                return
            if self.path.startswith(BLOB_PREFIX + "/"):
                self._blob()
                return
            path = self.path.split("?", 1)[0]
            if path in ("", "/"):
                path = "/index.html"
            target = (web_root / path.lstrip("/")).resolve()
            if web_root.resolve() not in target.parents or not target.is_file():
                self._send(404, b"not found", {"Content-Type": "text/plain"})
                return
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self._send(
                200,
                target.read_bytes(),
                {
                    "Content-Type": ctype,
                    "Cache-Control": "no-store",
                    "X-Content-Type-Options": "nosniff",
                    "Content-Security-Policy": (
                        "default-src 'self'; connect-src 'self' wss: https:; media-src 'self' blob: https:; "
                        "img-src 'self' data: blob: https:"
                    ),
                },
            )

        def _blob(self) -> None:
            """Evidence videos and pictures, only through a short-lived signed link."""
            path, _, query = self.path.partition("?")
            key = path[len(BLOB_PREFIX) + 1 :]
            params = dict(parse_qsl(query))
            blobs = app.blobs
            allowed = (
                isinstance(blobs, LocalBlobStore)
                and key.startswith(("evidence/", "photo-index/"))
                and blobs.verify_link(key, params.get("expires", ""), params.get("sig", ""))
            )
            if not allowed:
                self._send(404, b"not found", {"Content-Type": "text/plain"})
                return
            try:
                data = blobs.get(key)
            except (OSError, ValueError):
                self._send(404, b"not found", {"Content-Type": "text/plain"})
                return
            ctype = mimetypes.guess_type(key)[0] or "application/octet-stream"
            self._send(
                200,
                data,
                {"Content-Type": ctype, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
            )

    return Handler


def serve(app: App, host: str = "127.0.0.1", port: int = 8080) -> None:
    if isinstance(app.blobs, LocalBlobStore):
        secret = hashlib.sha256(b"local-links|" + app.fingerprint_key).digest()
        app.blobs.serve_over_http(BLOB_PREFIX, secret)
    server = ThreadingHTTPServer((host, port), make_handler(app))
    print(json.dumps({"listening": f"http://{host}:{port}"}))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
