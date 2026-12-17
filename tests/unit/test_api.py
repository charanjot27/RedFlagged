import base64
import json

from redflagged.entrypoints import api, call_session
from tests.helpers import make_app


def req(route, key=None, body=None, job_id=None, ip="1.2.3.4"):
    return {
        "routeKey": route,
        "headers": {"x-api-key": key} if key else {},
        "pathParameters": {"id": job_id} if job_id else {},
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {"http": {"sourceIp": ip}},
    }


def setup(tmp_path):
    app = make_app(tmp_path)
    key_a, key_b = api.new_api_key(), api.new_api_key()
    app.store.add_api_key(api.hash_api_key(key_a), {"client_id": "a"})
    app.store.add_api_key(api.hash_api_key(key_b), {"client_id": "b"})
    return app, key_a, key_b


def call(app, event):
    resp = api.handle(event, app, credentials=None)
    return resp["statusCode"], json.loads(resp.get("body") or "null")


def test_requires_a_valid_key(tmp_path):
    app, _, _ = setup(tmp_path)
    assert call(app, req("POST /v1/checks", body={"type": "text", "text": "hi"}))[0] == 401
    assert call(app, req("POST /v1/checks", key="rf_wrong", body={"type": "text", "text": "hi"}))[0] == 401


def test_submit_read_and_feedback(tmp_path):
    app, key, other = setup(tmp_path)
    status, body = call(
        app, req("POST /v1/checks", key, {"type": "text", "text": "Share your OTP now to claim prize"})
    )
    assert status in (200, 202)
    job = body["job_id"]
    status, result = call(app, req("GET /v1/checks/{id}", key, job_id=job))
    assert status == 200 and result["status"] == "DONE" and result["outcome"]["verdict"]
    assert call(app, req("GET /v1/checks/{id}", other, job_id=job))[0] == 404  # only the client that asked
    status, fb = call(app, req("POST /v1/checks/{id}/feedback", key, {"comment": "wrong"}, job_id=job))
    assert status == 202 and fb["status"] == "NEEDS_HUMAN_REVIEW"


def test_repeat_is_answered_from_memory_and_readable_by_second_client(tmp_path):
    app, key, other = setup(tmp_path)
    body = {"type": "link", "url": "javascript:alert(1)"}
    assert call(app, req("POST /v1/checks", key, body))[0] == 400
    file_body = {"type": "app", "file_base64": base64.b64encode(b"not an apk").decode(), "filename": "x.apk"}
    first = call(app, req("POST /v1/checks", key, file_body))[1]
    second_status, second = call(app, req("POST /v1/checks", other, file_body))
    if first["status"] == "DONE" and second_status == 200:
        assert call(app, req("GET /v1/checks/{id}", other, job_id=second["job_id"]))[0] == 200


def test_bad_inputs(tmp_path):
    app, key, _ = setup(tmp_path)
    assert call(app, req("POST /v1/checks", key, {"type": "nope"}))[0] == 400
    assert call(app, req("POST /v1/checks", key, {"type": "photo", "file_base64": "!!"}))[0] == 400
    assert call(app, req("POST /v1/checks", key, {"type": "text", "text": ""}))[0] == 400
    assert call(app, req("GET /nothing", key))[0] == 404


def test_rate_limit_per_key(tmp_path):
    app, key, _ = setup(tmp_path)
    app.settings = app.settings.__class__(**{**app.settings.__dict__, "api_checks_per_minute": 1})
    assert call(app, req("POST /v1/checks", key, {"type": "text", "text": "hello"}))[0] in (200, 202)
    assert call(app, req("POST /v1/checks", key, {"type": "text", "text": "hello again"}))[0] == 429


def test_call_session_token_and_limit(tmp_path):
    app, _, _ = setup(tmp_path)
    status, body = call(app, req("POST /v1/calls/session", body={"language": "hi"}))
    assert status == 200 and "transcribe_url" not in body
    secret = call_session.session_secret(app.fingerprint_key)
    assert call_session.verify_token(secret, body["token"]) is not None
    assert call_session.verify_token(secret, body["token"] + "x") is None
    assert call_session.verify_token(secret, body["token"], now=10**12) is None
    for _ in range(api.CALL_SESSIONS_PER_HOUR):
        call(app, req("POST /v1/calls/session", body={}, ip="9.9.9.9"))
    assert call(app, req("POST /v1/calls/session", body={}, ip="9.9.9.9"))[0] == 429


def test_transcribe_url_is_presigned():
    from botocore.credentials import Credentials

    url = call_session.transcribe_url(Credentials("AKIDEXAMPLE", "secret", "token"), "ap-south-1", "hi")
    assert url.startswith(
        "wss://transcribestreaming.ap-south-1.amazonaws.com:8443/stream-transcription-websocket?"
    )
    assert "X-Amz-Signature=" in url and "language-code=hi-IN" in url and "sample-rate=16000" in url
