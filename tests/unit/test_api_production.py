"""Production polish: health, the error shape, request ids, "auto" language."""

import json

from redflagged.entrypoints import api
from redflagged.entrypoints.health import health
from tests.helpers import make_app


def call(app, route, key=None, body=None, path=None, query=None, request_id=None):
    event = {
        "routeKey": route,
        "headers": {"x-api-key": key} if key else {},
        "pathParameters": path or {},
        "queryStringParameters": query or {},
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {
            "http": {"sourceIp": "1.2.3.4"},
            **({"requestId": request_id} if request_id else {}),
        },
    }
    resp = api.handle(event, app, credentials=None)
    return resp["statusCode"], json.loads(resp.get("body") or "null"), resp["headers"]


def test_health_needs_no_key_and_shows_no_secrets(tmp_path):
    app = make_app(tmp_path, telegram_bot_token="123:SECRET-TOKEN")
    status, body, headers = call(app, "GET /v1/health")
    assert status == 200
    assert body["status"] == "ok"
    assert set(body["checks"]) == {"store", "blobs", "sandbox", "factcheck", "ocr", "ai"}
    assert all(v in ("ok", "off", "error") for v in body["checks"].values())
    assert body["checks"]["sandbox"] == "off"  # tests build without the sandbox
    assert "SECRET" not in json.dumps(body)
    assert headers["X-Request-Id"]


def test_health_is_degraded_when_memory_fails(tmp_path):
    app = make_app(tmp_path)

    def broken(_job_id):
        raise ConnectionError("database unreachable")

    app.store.get_job = broken
    result = health(app)
    assert result["status"] == "degraded" and result["checks"]["store"] == "error"


def test_errors_have_plain_words_a_stable_code_and_a_request_id(tmp_path):
    app = make_app(tmp_path)
    status, body, headers = call(
        app, "POST /v1/checks", body={"type": "text", "text": "hi"}, request_id="abc-1"
    )
    assert status == 401
    assert body["code"] == "not_signed_in"
    assert "POST /v1/devices" in body["error"]
    assert body["request_id"] == "abc-1" == headers["X-Request-Id"]

    key = call(app, "POST /v1/devices")[1]["api_key"]
    for payload, code in [
        ({"type": "spaceship"}, "invalid_input"),
        ({"type": "link", "url": "ftp://x"}, "invalid_input"),
        ({"type": "text", "text": "  "}, "invalid_input"),
        ({"type": "photo", "file_base64": "%%%"}, "invalid_input"),
    ]:
        status, body, _ = call(app, "POST /v1/checks", key, payload)
        assert (status, body["code"]) == (400, code)
        assert body["error"][0].isupper() and body["error"].endswith(".")
    assert call(app, "GET /v1/checks/{id}", key, path={"id": "job_nope"})[1]["code"] == "not_found"
    assert call(app, "GET /v1/nothing")[1]["code"] == "not_found"


def test_unexpected_crash_is_a_500_without_details(tmp_path, caplog):
    app = make_app(tmp_path)
    key = call(app, "POST /v1/devices")[1]["api_key"]

    def boom(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    app.service.submit = boom
    status, body, headers = call(app, "POST /v1/checks", key, {"type": "text", "text": "OTP batao abhi"})
    assert status == 500 and body["code"] == "internal"
    assert "secret internal detail" not in json.dumps(body)
    assert body["request_id"] == headers["X-Request-Id"]
    assert "OTP batao" not in caplog.text  # never the item in the logs


def test_auto_language_follows_the_script():
    assert api.resolve_language("auto", "आपका खाता बंद हो जाएगा, OTP बताइए") == "hi"
    assert api.resolve_language("auto", "ਤੁਹਾਡਾ ਖਾਤਾ ਬੰਦ ਹੋ ਜਾਵੇਗਾ") == "pa"
    assert api.resolve_language("auto", "Your account is blocked") == "en"
    assert api.resolve_language("xx", "anything") == "en"
    assert api.resolve_language("hinglish") == "hinglish"


def test_auto_language_answer_comes_in_the_items_language(tmp_path):
    app = make_app(tmp_path)
    key = call(app, "POST /v1/devices")[1]["api_key"]
    _, sub, _ = call(
        app,
        "POST /v1/checks",
        key,
        {"type": "text", "text": "आपका खाता बंद हो जाएगा। अभी OTP बताइए।", "language": "auto"},
    )
    _, result, _ = call(app, "GET /v1/checks/{id}", key, path={"id": sub["job_id"]})
    assert "पक्का नहीं" in result["reply"] or "ख़तरा" in result["reply"]
