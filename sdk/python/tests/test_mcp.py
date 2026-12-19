import base64
import io
import json

from redflagged_shield.api import Client
from redflagged_shield.mcp import PROTOCOL_VERSION, Server, serve


def run(messages, api_url):
    stdin = io.StringIO("\n".join(json.dumps(m) for m in messages) + "\n")
    stdout = io.StringIO()
    serve(stdin, stdout, Server(lambda: Client(api_url)))
    return [json.loads(line) for line in stdout.getvalue().splitlines()]


def test_handshake_and_tool_list(fake_api):
    replies = run(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": PROTOCOL_VERSION},
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "ping"},
            {"jsonrpc": "2.0", "id": 4, "method": "nope"},
        ],
        fake_api.url,
    )
    assert [r["id"] for r in replies] == [1, 2, 3, 4]  # the notification gets no reply
    assert replies[0]["result"]["protocolVersion"] == PROTOCOL_VERSION
    names = [t["name"] for t in replies[1]["result"]["tools"]]
    assert names == ["check_link", "check_message", "scan_for_secrets", "check_file"]
    assert all(
        t["description"] and t["inputSchema"]["type"] == "object" for t in replies[1]["result"]["tools"]
    )
    assert replies[3]["error"]["code"] == -32601


def call(name, arguments, api_url):
    reply = run(
        [
            {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        ],
        api_url,
    )
    return reply[0]["result"]


def test_check_link_and_message(fake_api):
    link = call("check_link", {"url": "https://evil-bank.example/kyc"}, fake_api.url)
    assert link["structuredContent"]["verdict"] == "DANGER" and link["content"][0]["text"].startswith(
        "DANGER"
    )
    msg = call("check_message", {"text": "Lunch at 1?"}, fake_api.url)
    assert msg["structuredContent"]["verdict"] == "NOTHING_BAD_FOUND"
    assert call("check_link", {"url": "ftp://x"}, fake_api.url)["isError"] is True


def test_scan_for_secrets_is_local(fake_api):
    result = call("scan_for_secrets", {"text": "PAN ABCPE1234F, card 4111 1111 1111 1111"}, fake_api.url)
    kinds = {f["kind"] for f in result["structuredContent"]["findings"]}
    assert kinds == {"pan", "card_number"}
    assert "4111 1111 1111 1111" not in result["content"][0]["text"]
    assert fake_api.checked == []  # nothing was sent anywhere


def test_check_file(fake_api, tmp_path):
    apk = tmp_path / "wedding_card.pdf.apk"
    apk.write_bytes(b"PK\x03\x04 fake")
    result = call("check_file", {"path": str(apk)}, fake_api.url)
    sent = fake_api.checked[0]
    assert sent["type"] == "app" and base64.b64decode(sent["file_base64"]) == b"PK\x03\x04 fake"
    assert result["structuredContent"]["verdict"] in ("DANGER", "NOTHING_BAD_FOUND")
    assert call("check_file", {"path": str(tmp_path / "missing.apk")}, fake_api.url)["isError"] is True


def test_server_down_is_not_sure(tmp_path):
    result = call("check_message", {"text": "Share your OTP"}, "http://127.0.0.1:9")
    assert result["isError"] is True and "NOT SURE" in result["content"][0]["text"]
