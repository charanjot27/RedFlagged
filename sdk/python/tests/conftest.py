import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import redflagged_shield
from redflagged_shield import guard

VECTORS = [
    {**v, "text": v["text"].replace("[[]]", "")}  # fake secrets are stored split (see the file's comment)
    for v in json.loads((Path(__file__).resolve().parents[2] / "test-vectors.json").read_text())["vectors"]
]

# Built at runtime, so this file never contains a real-looking secret.
AWS_KEY = "AKIA" + "QX7RZ3TESTABCDEF"
GITHUB_TOKEN = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


class Recorder:
    def __init__(self):
        self.requests = []


def _handler(recorder):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _record(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            recorder.requests.append({"method": self.command, "path": self.path, "body": body})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        do_GET = do_POST = do_PUT = _record

    return Handler


class FakeRedFlagged:
    """Answers like the Red Flagged API: hosts containing 'evil' are DANGER."""

    def __init__(self):
        self.checked = []
        self.devices = 0


def _api_handler(api):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, data):
            raw = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            if self.path == "/v1/devices":
                api.devices += 1
                return self._send(201, {"api_key": "rf_test_key", "client_id": "dev_1"})
            if self.headers.get("X-Api-Key") != "rf_test_key":
                return self._send(401, {"error": "invalid API key"})
            api.checked.append(body)
            job = f"job_{len(api.checked)}"
            api.last = body
            return self._send(202, {"job_id": job, "status": "RUNNING"})

        def do_GET(self):
            if self.path.startswith("/v1/links/quick"):
                if not getattr(api, "quick", False):
                    return self._send(404, {"error": "not found"})  # an older server
                api.quick_urls.append(self.path)
                warn = "evil" in self.path
                return self._send(200, {"verdict": "NOT_SURE" if warn else "NOTHING_BAD_FOUND", "warn": warn})
            body = api.last
            target = body.get("url") or body.get("text") or body.get("filename") or ""
            verdict = "DANGER" if "evil" in target or "OTP" in target else "NOTHING_BAD_FOUND"
            reply = (
                "🚩 DANGER. Do not open this."
                if verdict == "DANGER"
                else "✅ Nothing bad found in our checks."
            )
            return self._send(
                200,
                {
                    "status": "DONE",
                    "outcome": {"verdict": verdict, "reasons": ["fake reason"]},
                    "reply": reply,
                    "evidence_path": "evidence.html?job=job_1&view=1.ab",
                },
            )

    return Handler


@pytest.fixture
def fake_api():
    api = FakeRedFlagged()
    api.last = {}
    api.quick = False
    api.quick_urls = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _api_handler(api))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    api.url = f"http://127.0.0.1:{srv.server_address[1]}"
    yield api
    srv.shutdown()


@pytest.fixture
def server():
    """A local HTTP server that records what it receives, reachable as http://shield-test.example:PORT
    (the name maps to 127.0.0.1 through a fake resolver, so the guard sees a non-local host)."""
    recorder = Recorder()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _handler(recorder))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    recorder.port = srv.server_address[1]
    yield recorder
    srv.shutdown()


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    """*.example names resolve to 127.0.0.1, so tests talk to the local server through a 'remote' name."""
    import socket

    real = socket.getaddrinfo

    def getaddrinfo(host, *args, **kwargs):
        if isinstance(host, str) and host.endswith(".example"):
            host = "127.0.0.1"
        return real(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.fixture(autouse=True)
def always_stop():
    yield
    active = guard.active()
    if active is not None:
        redflagged_shield.Protection(active).stop()


@pytest.fixture(autouse=True)
def no_proxy(monkeypatch):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("no_proxy", "*")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("REDFLAGGED_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("REDFLAGGED_API_KEY", raising=False)
    monkeypatch.delenv("REDFLAGGED_SHIELD", raising=False)
