"""Fixtures: the real Red Flagged server, a test page, and Chromium with the extension loaded."""

from __future__ import annotations

import functools
import http.server
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import pytest

EXTENSION = Path(__file__).resolve().parents[1]
PAGES = Path(__file__).resolve().parent / "pages"
CHROMIUM = "/opt/pw-browsers/chromium"

sync_api = pytest.importorskip("playwright.sync_api")
if not os.environ.get("DISPLAY"):
    pytest.skip("needs a display: run under xvfb-run", allow_module_level=True)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    if not shutil.which("redflagged"):
        pytest.skip("the redflagged server is not installed (pip install -e .)")
    port = _free_port()
    env = {**os.environ, "LOCAL_STORE": "memory", "LOCAL_DATA_DIR": str(tmp_path_factory.mktemp("rf"))}
    proc = subprocess.Popen(
        ["redflagged", "serve", "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(url + "/call.html", timeout=1)  # noqa: S310 - local test server
            break
        except OSError:
            time.sleep(0.2)
    else:
        proc.kill()
        pytest.fail("the Red Flagged server did not start")
    yield url
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="session")
def pages():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(PAGES))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture
def browser(tmp_path):
    args = [f"--disable-extensions-except={EXTENSION}", f"--load-extension={EXTENSION}"]
    with sync_api.sync_playwright() as p:
        launch = {"headless": False, "args": args}
        if Path(CHROMIUM).exists():
            launch["executable_path"] = CHROMIUM
        context = p.chromium.launch_persistent_context(str(tmp_path / "profile"), **launch)
        workers = context.service_workers
        worker = workers[0] if workers else context.wait_for_event("serviceworker")
        extension_id = worker.url.split("/")[2]
        yield context, worker, extension_id
        context.close()
