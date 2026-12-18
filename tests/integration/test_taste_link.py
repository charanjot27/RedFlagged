"""Runs the real throwaway browser against harmless local sample pages."""

import functools
import http.server
import os
import shutil
import threading
from pathlib import Path

import pytest

from redflagged.adapters.local_blobs import LocalBlobStore
from redflagged.adapters.sandbox_local import LocalSandboxRunner
from redflagged.application.checks.link import LinkCheck
from redflagged.application.ports import SandboxTask
from redflagged.domain.evidence import Strength
from redflagged.domain.items import Item, ItemKind
from redflagged.domain.sites import GenuineSites
from redflagged.domain.verdict import Verdict, decide

pytestmark = pytest.mark.sandbox

SAMPLES = Path(__file__).resolve().parents[1] / "samples" / "links"
DEFAULT_CHROMIUM = "/opt/pw-browsers/chromium"


def _chromium_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False
    return (
        bool(os.environ.get("PLAYWRIGHT_CHROMIUM_PATH"))
        or Path(DEFAULT_CHROMIUM).exists()
        or bool(shutil.which("chromium"))
    )


if not _chromium_available():
    pytest.skip("Playwright and Chromium are needed for sandbox tests", allow_module_level=True)


class _Handler(http.server.SimpleHTTPRequestHandler):
    received: list[bytes]

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/go":
            self.send_response(302)
            self.send_header("Location", "/fake_bank_kyc.html")
            self.end_headers()
            return
        if self.path == "/to-private":
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/recipe.html")
            self.end_headers()
            return
        super().do_GET()

    def do_POST(self):
        self.received.append(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()


@pytest.fixture(scope="module")
def server():
    received: list[bytes] = []
    handler = functools.partial(type("H", (_Handler,), {"received": received}), directory=str(SAMPLES))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}", received
    httpd.shutdown()


@pytest.fixture
def runner(tmp_path):
    env = {}
    if not os.environ.get("PLAYWRIGHT_CHROMIUM_PATH") and Path(DEFAULT_CHROMIUM).exists():
        env["PLAYWRIGHT_CHROMIUM_PATH"] = DEFAULT_CHROMIUM
    return LocalSandboxRunner(LocalBlobStore(tmp_path / "blobs"), extra_env=env)


def run(runner, url, allow=("127.0.0.1", "localhost"), job="job_it"):
    return runner.run(
        SandboxTask(
            kind="link",
            job_id=job,
            inputs={"url": url, "bait": True, "max_steps": 3, "allow_private_hosts": list(allow)},
            timeout_seconds=60,
        )
    )


def test_phishing_sample_leaks_bait_and_is_recorded(server, runner):
    base, received = server
    report = run(runner, f"{base}/go")
    assert report["final_url"].endswith("/fake_bank_kyc.html")
    leaked = {(leak["field"], leak["host"]) for leak in report["bait_leaks"]}
    assert {("phone", "localhost"), ("otp", "localhost")} <= leaked
    assert [f["fields"] for f in report["forms"]] == [["phone"], ["otp"]]
    assert report["video_key"] == "evidence/job_it.mp4" or report["video_key"] == "evidence/job_it.webm"
    assert runner.blobs.get(report["video_key"])
    assert any(b.startswith(b"otp=") for b in received)

    # The same observations, judged: proof, so Danger.
    result = LinkCheck(runner, GenuineSites.default(), guard=lambda u: u).judge(f"{base}/go", False, report)
    assert result.evidence[0].strength is Strength.PROOF
    assert decide([result]) is Verdict.DANGER


def test_harmless_page_has_no_leak(server, runner):
    base, _ = server
    report = run(runner, f"{base}/recipe.html", job="job_recipe")
    assert report["bait_leaks"] == []
    assert report["forms"] == []
    assert "Masala chai" in report["title"]


def test_redirect_to_a_private_host_is_blocked(server, runner):
    base, _ = server
    report = run(runner, f"{base}/to-private", allow=("127.0.0.1",), job="job_private")
    assert any(b["host"] == "localhost" for b in report["blocked_requests"])
    assert report["final_url"] == ""


def test_full_link_check_through_the_runner(server, runner):
    base, _ = server
    check = LinkCheck(runner, GenuineSites.default(), timeout_seconds=60, guard=lambda u: u)
    # LinkCheck never sets allow_private_hosts, so the sandbox must refuse 127.0.0.1 by itself.
    result = check.run(Item(kind=ItemKind.LINK, url=f"{base}/go", extra={"job_id": "job_guard"}))
    assert not result.completed
    assert decide([result]) is Verdict.NOT_SURE
