"""The sandbox egress proxy: allowed hosts pass and are logged, private ones get 403."""

import asyncio
import functools
import http.server
import importlib.util
import json
import socket
import threading
import time
from pathlib import Path

import pytest

PROXY_FILE = Path(__file__).resolve().parents[2] / "sandbox" / "proxy" / "logging_proxy.py"
spec = importlib.util.spec_from_file_location("logging_proxy", PROXY_FILE)
logging_proxy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(logging_proxy)


@pytest.fixture(scope="module")
def origin(tmp_path_factory):
    root = tmp_path_factory.mktemp("www")
    (root / "hello.txt").write_text("hello")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *a: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_port
    httpd.shutdown()


@pytest.fixture
def proxy(tmp_path, origin):
    log = tmp_path / "proxy.jsonl"
    loop = asyncio.new_event_loop()
    holder = {}

    def serve():
        asyncio.set_event_loop(loop)
        p = logging_proxy.Proxy(log, frozenset({"127.0.0.1"}), allowed_ports=frozenset({origin}))
        server = loop.run_until_complete(asyncio.start_server(p.handle, "127.0.0.1", 0))
        holder["server"] = server
        loop.run_forever()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    for _ in range(100):
        if "server" in holder:
            break
        time.sleep(0.05)
    port = holder["server"].sockets[0].getsockname()[1]
    yield port, log
    loop.call_soon_threadsafe(loop.stop)


def ask(proxy_port, url):
    with socket.create_connection(("127.0.0.1", proxy_port), timeout=5) as s:
        s.sendall(f"GET {url} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        data = b""
        while chunk := s.recv(4096):
            data += chunk
    return data


def last_record(log):
    """The proxy logs after the connection closes: wait briefly for the line."""
    for _ in range(100):
        if log.exists() and log.read_text().strip():
            return json.loads(log.read_text().splitlines()[-1])
        time.sleep(0.02)
    raise AssertionError("proxy wrote no log line")


def test_allowed_host_passes_and_is_logged(proxy, origin):
    port, log = proxy
    assert b"hello" in ask(port, f"http://127.0.0.1:{origin}/hello.txt")
    record = last_record(log)
    assert record["outcome"] == "ok" and record["host"] == "127.0.0.1" and record["bytes_down"] > 0


@pytest.mark.parametrize(
    "target", ["http://localhost:{port}/hello.txt", "http://169.254.169.254/latest/meta-data/"]
)
def test_private_hosts_are_refused(proxy, origin, target):
    port, log = proxy
    assert ask(port, target.format(port=origin)).startswith(b"HTTP/1.1 403")
    assert last_record(log)["outcome"].startswith("blocked")


def test_public_ip_check():
    assert logging_proxy.is_public_ip("1.1.1.1")
    assert not logging_proxy.is_public_ip("::ffff:10.0.0.1")
