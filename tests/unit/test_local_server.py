import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import pytest

from redflagged.entrypoints.local_server import make_handler
from tests.helpers import make_app


@pytest.fixture
def server(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "call.html").write_text("<p>call</p>")
    (tmp_path / "secret.txt").write_text("nope")
    app = make_app(tmp_path / "data")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app, web))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


def request(port, method, path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(method, path, body=json.dumps(body) if body is not None else None)
    resp = conn.getresponse()
    return resp.status, resp.read()


def test_static_pages_and_no_path_escape(server):
    assert request(server, "GET", "/call.html")[0] == 200
    assert request(server, "GET", "/../secret.txt")[0] == 404
    assert request(server, "GET", "/%2e%2e/secret.txt")[0] == 404


def test_local_call_mode_end_to_end(server):
    status, body = request(server, "POST", "/v1/calls/session", {"language": "en"})
    token = json.loads(body)["token"]
    status, body = request(
        server, "POST", "/local/calls/sentence", {"token": token, "sentence": "Tell me the OTP now", "ts": 1}
    )
    assert status == 200 and json.loads(body)["level"] == "WARN"
    assert (
        request(server, "POST", "/local/calls/sentence", {"token": "forged.1.x", "sentence": "hi"})[0] == 401
    )


def test_api_needs_key(server):
    assert request(server, "POST", "/v1/checks", {"type": "text", "text": "hi"})[0] == 401


def test_logged_paths_never_contain_phone_numbers():
    from redflagged.entrypoints.local_server import redact_path

    assert redact_path("/v1/numbers/919876543210/report") == "/v1/numbers/<number>/report"
    assert redact_path("/v1/numbers/+919876543210?x=1") == "/v1/numbers/<number>"
    assert redact_path("/v1/checks/job_ab12") == "/v1/checks/job_ab12"


def test_job_ids_with_digits_are_kept():
    from redflagged.entrypoints.local_server import redact_path

    assert redact_path("/v1/checks/job_8182f506ac4b486592a6") == "/v1/checks/job_8182f506ac4b486592a6"


def test_evidence_files_only_through_fresh_signed_links(tmp_path):
    from redflagged.adapters.local_blobs import LocalBlobStore
    from redflagged.entrypoints.local_server import BLOB_PREFIX

    app = make_app(tmp_path / "data")
    if not isinstance(app.blobs, LocalBlobStore):
        pytest.skip("local blob store not in use")
    app.blobs.serve_over_http(BLOB_PREFIX, b"k" * 32)
    app.blobs.put("evidence/job_x.mp4", b"video-bytes")
    app.blobs.put("incoming/secret.bin", b"original")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app, tmp_path))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        link = app.blobs.presign_get("evidence/job_x.mp4", 60)
        assert link.startswith(BLOB_PREFIX + "/evidence/job_x.mp4?")
        assert request(port, "GET", link) == (200, b"video-bytes")
        assert request(port, "GET", link.replace("sig=", "sig=0"))[0] == 404  # tampered
        assert request(port, "GET", BLOB_PREFIX + "/evidence/job_x.mp4")[0] == 404  # unsigned
        # originals are never served, even with a valid signature
        assert request(port, "GET", app.blobs.presign_get("incoming/secret.bin", 60))[0] == 404
        expired = app.blobs.presign_get("evidence/job_x.mp4", -10)
        assert request(port, "GET", expired)[0] == 404
    finally:
        srv.shutdown()
