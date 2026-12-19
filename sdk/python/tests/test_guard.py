import http.client
import io
import json
import socket
import urllib.request

import pytest

import redflagged_shield
from redflagged_shield import DataLeakBlocked, protect, protected
from tests.conftest import AWS_KEY


def post_urllib(port, body, host="shield-test.example"):
    req = urllib.request.Request(f"http://{host}:{port}/upload", data=body, method="POST")
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status


def test_warn_mode_reports_and_still_sends(server):
    err = io.StringIO()
    events = []
    with protect(mode="warn", on_event=events.append, stream=err):
        assert post_urllib(server.port, f"key={AWS_KEY}".encode()) == 200
    assert len(server.requests) == 1  # it was sent
    assert len(events) == 1 and events[0].findings[0].kind == "aws_access_key_id"
    assert events[0].host == "shield-test.example" and not events[0].blocked
    line = err.getvalue()
    assert "AWS access key" in line and "shield-test.example" in line
    assert AWS_KEY not in line  # never the full value


def test_block_mode_raises_and_nothing_leaves(server):
    with protect(mode="block", stream=io.StringIO()), pytest.raises(DataLeakBlocked) as caught:
        post_urllib(server.port, b"card=4111111111111111&cvv=123")
    assert server.requests == []
    assert {f.kind for f in caught.value.event.findings} == {"card_number", "cvv"}


def test_http_client_direct_and_url_query(server):
    events = []
    with protect(mode="warn", on_event=events.append, stream=io.StringIO()):
        conn = http.client.HTTPConnection("shield-test.example", server.port, timeout=5)
        conn.request("GET", "/verify?aadhaar=2341%202341%202346")
        conn.getresponse().read()
    assert events and events[0].findings[0].kind == "aadhaar" and events[0].findings[0].where == "url"
    assert "?" not in events[0].url  # the query never appears in reports


def test_clean_requests_and_local_hosts_are_quiet(server):
    events = []
    with protect(mode="block", on_event=events.append, stream=io.StringIO()):
        assert post_urllib(server.port, b'{"order": "ORD-1", "ts": 1734567890}') == 200
        assert post_urllib(server.port, f"key={AWS_KEY}".encode(), host="127.0.0.1") == 200  # localhost
    assert events == [] and len(server.requests) == 2


def test_allow_hosts(server):
    with protect(mode="block", allow_hosts=["example"], stream=io.StringIO()):
        assert post_urllib(server.port, b"password=hunter2secret") == 200


def test_min_severity(server):
    events = []
    with protect(mode="warn", on_event=events.append, stream=io.StringIO()):
        post_urllib(server.port, b"contact=asha@example.com")  # email is low: quiet by default
    assert events == []
    with protect(mode="warn", on_event=events.append, min_severity="low", stream=io.StringIO()):
        post_urllib(server.port, b"contact=asha@example.com")
    assert [f.kind for e in events for f in e.findings] == ["email"]


def test_stop_restores_everything():
    import urllib3.connection  # noqa: F401  (installed in the main project)

    originals = (http.client.HTTPConnection.request, socket.create_connection)
    handle = protect(stream=io.StringIO())
    assert http.client.HTTPConnection.request is not originals[0]
    protect(stream=io.StringIO())  # calling again is safe (no double wrapping)
    handle2 = redflagged_shield.Protection(redflagged_shield.active())
    handle2.stop()
    handle.stop()
    assert (http.client.HTTPConnection.request, socket.create_connection) == originals
    assert redflagged_shield.active() is None


def test_protected_as_context_manager_and_decorator(server):
    @protected(mode="block", stream=io.StringIO())
    def leak():
        post_urllib(server.port, b"password=hunter2secret")

    with pytest.raises(DataLeakBlocked):
        leak()
    assert redflagged_shield.active() is None  # off again after the function
    assert post_urllib(server.port, b"password=hunter2secret") == 200


def test_requests_library(server):
    requests = pytest.importorskip("requests")
    with protect(mode="block", stream=io.StringIO()):
        with pytest.raises(DataLeakBlocked):
            requests.post(
                f"http://shield-test.example:{server.port}/x", json={"pan": "ABCPE1234F"}, timeout=5
            )
        assert requests.get(f"http://shield-test.example:{server.port}/ok", timeout=5).status_code == 200
    assert [r["path"] for r in server.requests] == ["/ok"]


def test_httpx_library(server):
    httpx = pytest.importorskip("httpx")
    with (
        protect(mode="block", stream=io.StringIO()),
        httpx.Client() as client,
        pytest.raises(DataLeakBlocked),
    ):
        client.post(f"http://shield-test.example:{server.port}/x", content=b"otp=482913")
    assert server.requests == []


def test_threads_share_one_guard(server):
    import threading

    events = []
    with protect(mode="warn", on_event=events.append, stream=io.StringIO()):
        threads = [
            threading.Thread(target=post_urllib, args=(server.port, b"password=hunter2secret"))
            for _ in range(8)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert len(events) == 8 and len(server.requests) == 8


def test_events_are_json_friendly(server):
    with protect(mode="warn", stream=io.StringIO()) as handle:
        post_urllib(server.port, b"password=hunter2secret")
    data = json.dumps([e.to_dict() for e in handle.events])
    assert "hunter2secret" not in data


def test_aiohttp_library(server):
    aiohttp = pytest.importorskip("aiohttp")
    import asyncio

    async def go():
        resolver = aiohttp.resolver.ThreadedResolver()
        connector = aiohttp.TCPConnector(resolver=resolver)
        async with aiohttp.ClientSession(connector=connector) as session:
            with pytest.raises(DataLeakBlocked):
                await session.post(f"http://shield-test.example:{server.port}/x", json={"otp": "482913"})
            async with session.get(f"http://shield-test.example:{server.port}/ok") as resp:
                return resp.status

    with protect(mode="block", stream=io.StringIO()):
        assert asyncio.run(go()) == 200
    assert [r["path"] for r in server.requests] == ["/ok"]


def test_httpx_async(server):
    httpx = pytest.importorskip("httpx")
    import asyncio

    async def go():
        async with httpx.AsyncClient() as client:
            with pytest.raises(DataLeakBlocked):
                await client.post(
                    f"http://shield-test.example:{server.port}/x", data={"password": "hunter2secret"}
                )

    with protect(mode="block", stream=io.StringIO()):
        asyncio.run(go())
    assert server.requests == []


def test_warning_is_printed_once(server, capfd):
    with protect(mode="warn"):
        post_urllib(server.port, b"password=hunter2secret")
    err = capfd.readouterr().err
    assert err.count("Red Flagged Shield") == 1
