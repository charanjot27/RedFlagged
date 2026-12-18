import json

from redflagged.entrypoints.intake import handle


class Queue:
    def __init__(self):
        self.sent = []

    def send(self, body):
        self.sent.append(body)


def event(secret, body):
    return {"headers": {"x-telegram-bot-api-secret-token": secret}, "body": body, "isBase64Encoded": False}


def test_good_secret_is_queued():
    q = Queue()
    resp = handle(event("s3cret", json.dumps({"update_id": 1})), "s3cret", q)
    assert resp["statusCode"] == 200 and len(q.sent) == 1


def test_bad_or_missing_secret_is_rejected():
    q = Queue()
    assert handle(event("nope", "{}"), "s3cret", q)["statusCode"] == 401
    assert handle({"headers": {}, "body": "{}"}, "s3cret", q)["statusCode"] == 401
    assert handle(event("", "{}"), "", q)["statusCode"] == 401  # never accept when no secret is configured
    assert q.sent == []


def test_garbage_and_huge_bodies():
    q = Queue()
    assert handle(event("s", "not json"), "s", q)["statusCode"] == 400
    assert handle(event("s", json.dumps({"x": 1})), "s", q)["statusCode"] == 400
    assert handle(event("s", "x" * 300_000), "s", q)["statusCode"] == 413
    assert q.sent == []
