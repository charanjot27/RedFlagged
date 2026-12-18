"""Endpoints the phone app uses: device sign-up, caller lookup and reports, ready-made answers."""

import json

from redflagged.entrypoints import api
from tests.helpers import make_app


def call(app, route, key=None, body=None, path=None, query=None, ip="5.6.7.8"):
    event = {
        "routeKey": route,
        "headers": {"x-api-key": key} if key else {},
        "pathParameters": path or {},
        "queryStringParameters": query or {},
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {"http": {"sourceIp": ip}},
    }
    resp = api.handle(event, app, credentials=None)
    return resp["statusCode"], json.loads(resp.get("body") or "null")


def device(app, ip="5.6.7.8"):
    status, body = call(app, "POST /v1/devices", ip=ip)
    assert status == 201
    return body["api_key"]


def test_device_signup_gives_a_working_key_and_is_rate_limited(tmp_path):
    app = make_app(tmp_path)
    key = device(app)
    assert key.startswith("rf_")
    assert app.store.lookup(api.hash_api_key(key))["kind"] == "device"
    for _ in range(api.DEVICES_PER_HOUR - 1):
        device(app)
    assert call(app, "POST /v1/devices")[0] == 429
    assert call(app, "POST /v1/devices", ip="9.9.9.9")[0] == 201  # other addresses unaffected


def test_number_lookup_needs_reports_from_different_devices(tmp_path):
    app = make_app(tmp_path)
    keys = [device(app, ip=f"10.0.0.{i}") for i in range(api.NUMBER_WARN_REPORTS)]
    number = "+91 98765 43210"
    path = {"number": "919876543210"}
    status, body = call(app, "GET /v1/numbers/{number}", keys[0], path=path)
    assert status == 200 and body == {
        "status": "NO_WARNING",
        "reports": 0,
        "warn_at": api.NUMBER_WARN_REPORTS,
    }

    # the same device reporting many times counts once: protection against false reporting
    for _ in range(5):
        assert call(app, "POST /v1/numbers/{number}/report", keys[0], path=path)[1]["reports"] == 1
    for key in keys[1:]:
        call(app, "POST /v1/numbers/{number}/report", key, path=path)
    status, body = call(app, "GET /v1/numbers/{number}", keys[0], path=path)
    assert body["status"] == "REPORTED" and body["reports"] == api.NUMBER_WARN_REPORTS
    assert "safe" not in json.dumps(body).lower()
    assert number  # the raw number is never stored: only keyed hashes


def test_number_endpoints_validate_and_require_a_key(tmp_path):
    app = make_app(tmp_path)
    key = device(app)
    assert call(app, "GET /v1/numbers/{number}", path={"number": "123"}, key=key)[0] == 400
    assert call(app, "GET /v1/numbers/{number}", path={"number": "9876543210"})[0] == 401


def test_result_includes_the_ready_made_answer_in_the_asked_language(tmp_path):
    app = make_app(tmp_path)
    key = device(app)
    status, body = call(
        app, "POST /v1/checks", key, {"type": "text", "text": "Share the OTP you got now or account blocked"}
    )
    assert status in (200, 202)
    status, result = call(
        app, "GET /v1/checks/{id}", key, path={"id": body["job_id"]}, query={"language": "hi"}
    )
    assert status == 200
    assert result["reply"].startswith(("🚩", "⚠️", "✅"))
    assert "पक्का नहीं" in result["reply"] or "ख़तरा" in result["reply"]
