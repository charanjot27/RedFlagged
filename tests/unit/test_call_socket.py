import json

from redflagged.entrypoints import call_session, call_socket
from tests.helpers import make_app


class Management:
    def __init__(self):
        self.posts = []

    def post_to_connection(self, ConnectionId, Data):
        self.posts.append((ConnectionId, json.loads(Data)))


def ev(route, cid="c1", body=None, token=None):
    e = {"requestContext": {"routeKey": route, "connectionId": cid, "domainName": "x", "stage": "calls"}}
    if body is not None:
        e["body"] = json.dumps(body)
    if token is not None:
        e["queryStringParameters"] = {"token": token}
    return e


def test_connect_needs_a_valid_token(tmp_path):
    app = make_app(tmp_path)
    assert call_socket.handle(ev("$connect", token="bad"), app)["statusCode"] == 401
    token = call_session.issue_token(call_session.session_secret(app.fingerprint_key))
    assert call_socket.handle(ev("$connect", token=token), app)["statusCode"] == 200


def test_otp_request_warns_and_advice_given_and_state_deleted(tmp_path):
    app = make_app(tmp_path)
    mgmt = Management()
    token = call_session.issue_token(call_session.session_secret(app.fingerprint_key))
    call_socket.handle(ev("$connect", token=token), app)
    body = {"sentence": "Please tell me the OTP you just received", "ts": 100, "lang": "en"}
    assert call_socket.handle(ev("$default", body=body), app, management=lambda e: mgmt)["statusCode"] == 200
    level = mgmt.posts[-1][1]
    assert level["level"] == "WARN" and "call back" in level["advice"]
    advice = {"sentence": "Never share your OTP with anyone", "ts": 200, "lang": "en"}
    call_socket.handle(ev("$default", body=advice), app, management=lambda e: mgmt)
    assert mgmt.posts[-1][1]["level"] != "WARN"
    call_socket.handle(ev("$disconnect"), app)
    assert app.store.get_call_state("c1") is None


def test_unknown_connection_is_refused(tmp_path):
    app = make_app(tmp_path)
    body = {"sentence": "hello", "ts": 1}
    assert call_socket.handle(ev("$default", cid="ghost", body=body), app)["statusCode"] == 403
