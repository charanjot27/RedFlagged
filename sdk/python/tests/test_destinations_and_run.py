import io
import json
import os
import stat
import subprocess
import sys
import textwrap
import urllib.request
from pathlib import Path

import pytest

from redflagged_shield import DataLeakBlocked, protect

SRC = Path(__file__).resolve().parents[1] / "src"


def get(port, host):
    with urllib.request.urlopen(f"http://{host}:{port}/page", timeout=5) as resp:
        return resp.status


def test_dangerous_destination_is_reported_then_blocked(server, fake_api):
    events = []
    with protect(
        mode="block",
        check_destinations=True,
        server=fake_api.url,
        on_event=events.append,
        stream=io.StringIO(),
    ) as h:
        assert get(server.port, "evil-login.example") == 200  # first request: check starts in the background
        h.wait_for_destination_checks(10)
        with pytest.raises(DataLeakBlocked):
            get(server.port, "evil-login.example")
        assert get(server.port, "good-site.example") == 200
        h.wait_for_destination_checks(10)
    sent = [c["url"] for c in fake_api.checked]
    assert sent == ["http://evil-login.example/", "http://good-site.example/"]  # origins only, once each
    assert any(f.kind == "dangerous_destination" for e in events for f in e.findings)
    assert fake_api.devices == 1


def test_quick_address_check_is_used_when_the_server_has_it(server, fake_api):
    fake_api.quick = True
    events = []
    with protect(
        mode="block",
        check_destinations=True,
        server=fake_api.url,
        on_event=events.append,
        stream=io.StringIO(),
    ) as h:
        assert get(server.port, "evil-login.example") == 200
        h.wait_for_destination_checks(10)
        with pytest.raises(DataLeakBlocked):
            get(server.port, "evil-login.example")
    assert fake_api.checked == []  # no slow full check was needed
    assert fake_api.quick_urls == ["/v1/links/quick?url=http%3A%2F%2Fevil-login.example%2F"]


def test_device_key_is_cached_privately(server, fake_api, tmp_path):
    with protect(mode="warn", check_destinations=True, server=fake_api.url, stream=io.StringIO()) as h:
        get(server.port, "site-one.example")
        h.wait_for_destination_checks(10)
    cache = Path(os.environ["REDFLAGGED_HOME"]) / "shield.json"
    assert json.loads(cache.read_text())["keys"][fake_api.url] == "rf_test_key"
    assert stat.S_IMODE(cache.stat().st_mode) == 0o600


def test_api_down_fails_open_with_a_notice(server):
    err = io.StringIO()
    with protect(mode="block", check_destinations=True, server="http://127.0.0.1:9", stream=err) as h:
        assert get(server.port, "unknown-site.example") == 200
        h.wait_for_destination_checks(10)
        assert get(server.port, "unknown-site.example") == 200
    assert "could not check unknown-site.example" in err.getvalue()


def _child_env(**extra):
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    env.update(NO_PROXY="*", PYTHONPATH=str(SRC), **extra)
    return env


APP = textwrap.dedent(
    """
    import socket, sys, urllib.request
    real = socket.getaddrinfo
    socket.getaddrinfo = lambda h, *a, **k: real("127.0.0.1" if str(h).endswith(".example") else h, *a, **k)
    req = urllib.request.Request("http://app-server.example:%s/x", data=b"password=hunter2secret", method="POST")
    try:
        urllib.request.urlopen(req, timeout=5)
        print("SENT")
    except Exception as exc:
        print("STOPPED", type(exc).__name__)
    """
)


def test_run_mode_turns_shield_on_without_code_changes(server, tmp_path):
    app = tmp_path / "app.py"
    app.write_text(APP % server.port)
    out = subprocess.run(
        [sys.executable, "-m", "redflagged_shield", "run", "--block", "--", sys.executable, str(app)],
        env=_child_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "STOPPED DataLeakBlocked" in out.stdout, out.stderr
    assert "password" in out.stderr and "hunter2secret" not in out.stderr
    assert server.requests == []


def test_pth_hook_turns_shield_on_from_the_environment(server, tmp_path):
    app = tmp_path / "app.py"
    app.write_text("import redflagged_shield_boot\n" + APP % server.port)
    out = subprocess.run(
        [sys.executable, str(app)],
        env=_child_env(REDFLAGGED_SHIELD="warn"),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "SENT" in out.stdout and "Red Flagged Shield" in out.stderr
    quiet = subprocess.run(
        [sys.executable, str(app)], env=_child_env(), capture_output=True, text=True, timeout=60
    )
    assert "Red Flagged Shield" not in quiet.stderr  # off unless REDFLAGGED_SHIELD is set


def test_scan_command(tmp_path):
    (tmp_path / "config.env").write_text("AWS_KEY=" + "AKIA" + "QX7RZ3TESTABCDEF\n")
    (tmp_path / "notes.txt").write_text("nothing here\n")
    out = subprocess.run(
        [sys.executable, "-m", "redflagged_shield", "scan", str(tmp_path)],
        env=_child_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 1 and "AWS access key" in out.stdout and "QX7RZ3TESTABCDEF" not in out.stdout


def test_doctor_runs(fake_api):
    out = subprocess.run(
        [sys.executable, "-m", "redflagged_shield", "doctor"],
        env=_child_env(REDFLAGGED_SERVER=fake_api.url, REDFLAGGED_HOME=os.environ["REDFLAGGED_HOME"]),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 0 and "reachable" in out.stdout and "http.client" in out.stdout
