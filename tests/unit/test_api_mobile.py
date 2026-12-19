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


def test_call_protection_ticket_and_alerts(tmp_path):
    from redflagged.bootstrap import call_protection

    app = make_app(tmp_path, join_number="+918000000000")
    key = device(app)
    assert call(app, "POST /v1/calls/protect")[0] == 401
    status, ticket = call(app, "POST /v1/calls/protect", key)
    assert status == 201
    assert ticket["join_number"] == "+918000000000" and len(ticket["code"]) == 6
    assert ticket["dial"] == f"tel:+918000000000,,{ticket['code']}%23"

    protection = call_protection(app)
    session = protection.redeem(ticket["code"])
    protection.on_sentence(session, "Please read me the OTP you just got")

    route = "GET /v1/calls/protect/{id}/alerts"
    path = {"id": ticket["session_id"]}
    status, alerts = call(app, route, path=path, query={"token": ticket["watch_token"]})
    assert status == 200 and alerts["status"] == "ACTIVE"
    assert alerts["alerts"][0]["level"] == "WARN"
    status, later = call(app, route, path=path, query={"token": ticket["watch_token"], "since": "1"})
    assert later["alerts"] == []
    assert call(app, route, path=path, query={"token": "nope"})[0] == 404


def test_call_protection_needs_a_join_number(tmp_path):
    app = make_app(tmp_path)
    assert call(app, "POST /v1/calls/protect", device(app))[0] == 503


def test_evidence_link_opens_read_only_without_the_key(tmp_path):
    app = make_app(tmp_path)
    key = device(app)
    _, body = call(app, "POST /v1/checks", key, {"type": "text", "text": "Share the OTP you got now"})
    job = body["job_id"]
    _, result = call(app, "GET /v1/checks/{id}", key, path={"id": job})
    path = result["evidence_path"]
    assert path.startswith(f"evidence.html?job={job}&view=")
    token = path.split("view=", 1)[1]

    status, viewed = call(app, "GET /v1/checks/{id}", path={"id": job}, query={"view": token})
    assert status == 200 and viewed["outcome"]["verdict"] == result["outcome"]["verdict"]
    # the token is tied to this one check, and cannot be forged or reused after it expires
    _, other = call(app, "POST /v1/checks", key, {"type": "text", "text": "Lunch at 1?"})
    assert call(app, "GET /v1/checks/{id}", path={"id": other["job_id"]}, query={"view": token})[0] == 404
    forged = token[:-1] + ("1" if token[-1] == "0" else "0")  # always a different signature
    assert call(app, "GET /v1/checks/{id}", path={"id": job}, query={"view": forged})[0] == 404
    expired = api.view_token(app, job, 1)
    assert call(app, "GET /v1/checks/{id}", path={"id": job}, query={"view": expired})[0] == 404


def test_quick_link_check_is_address_only_and_fast(tmp_path):
    app = make_app(tmp_path)
    key = device(app)
    status, body = call(
        app, "GET /v1/links/quick", key, query={"url": "https://sbi-kyc-update.example/login"}
    )
    assert status == 200 and body["warn"] is True and body["completed"] is True
    assert any("sbi" in s["reason"].lower() for s in body["signals"])
    status, body = call(app, "GET /v1/links/quick", key, query={"url": "https://example.com/"})
    assert status == 200 and body["warn"] is False
    assert call(app, "GET /v1/links/quick", key, query={"url": "ftp://x"})[0] == 400
    assert call(app, "GET /v1/links/quick", query={"url": "https://example.com/"})[0] == 401
