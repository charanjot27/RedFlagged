import textwrap

import pytest

from redflagged.adapters.local_blobs import LocalBlobStore
from redflagged.adapters.sandbox_local import LocalSandboxRunner
from redflagged.application.ports import SandboxTask

SCRIPTS = {
    "good": """
        import argparse, json, os, pathlib
        p = argparse.ArgumentParser(); p.add_argument("--task"); p.add_argument("--out"); a = p.parse_args()
        task = json.load(open(a.task))
        out = pathlib.Path(a.out)
        (out / "video.mp4").write_bytes(b"fake-mp4")
        json.dump({"env": sorted(os.environ), "home": os.environ["HOME"], "inputs": task["inputs"],
                   "video_key": "evil/override"}, open(out / "report.json", "w"))
    """,
    "garbled": """
        import argparse, pathlib
        p = argparse.ArgumentParser(); p.add_argument("--task"); p.add_argument("--out"); a = p.parse_args()
        (pathlib.Path(a.out) / "report.json").write_text("{not json")
    """,
    "silent": """
        import sys
        sys.exit(1)
    """,
    "slow": """
        import time
        time.sleep(60)
    """,
}


@pytest.fixture
def runner(tmp_path, monkeypatch):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    for name, body in SCRIPTS.items():
        (sandbox / f"taste_{name}.py").write_text(textwrap.dedent(body))
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "must-not-leak")
    monkeypatch.setattr("redflagged.adapters.sandbox_local.GRACE_SECONDS", 0)
    return LocalSandboxRunner(LocalBlobStore(tmp_path / "blobs"), sandbox_dir=sandbox)


def task(kind, timeout=20, job="job_1"):
    return SandboxTask(kind=kind, job_id=job, inputs={"url": "https://x.example/"}, timeout_seconds=timeout)


def test_clean_environment_and_video_upload(runner):
    report = runner.run(task("good"))
    assert "AWS_SECRET_ACCESS_KEY" not in report["env"]
    assert report["home"].endswith("/home")
    assert report["inputs"] == {"url": "https://x.example/"}
    assert report["video_key"] == "evidence/job_1.mp4"
    assert runner.blobs.get("evidence/job_1.mp4") == b"fake-mp4"


def test_garbled_report_raises(runner):
    with pytest.raises(RuntimeError, match="not valid JSON"):
        runner.run(task("garbled"))


def test_missing_report_raises(runner):
    with pytest.raises(RuntimeError, match="no report"):
        runner.run(task("silent"))


def test_timeout_kills_the_run(runner):
    with pytest.raises(TimeoutError):
        runner.run(task("slow", timeout=1))


@pytest.mark.parametrize(("kind", "job"), [("../x", "job_1"), ("Link", "job_1"), ("good", "../../etc")])
def test_bad_names_are_refused(runner, kind, job):
    with pytest.raises(ValueError):
        runner.run(task(kind, job=job))


def test_child_is_told_where_our_browsers_are(tmp_path, monkeypatch):
    """Playwright installs browsers under the home folder; the child's home is empty."""
    browsers = tmp_path / "cache" / "ms-playwright"
    browsers.mkdir(parents=True)
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr("sys.platform", "linux")
    runner = LocalSandboxRunner(LocalBlobStore(tmp_path / "blobs"))
    env = runner._child_env(tmp_path / "home")
    assert env["PLAYWRIGHT_BROWSERS_PATH"] == str(browsers)
    assert env["HOME"] == str(tmp_path / "home")
    assert "AWS_ACCESS_KEY_ID" not in env


def test_explicit_browsers_path_is_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", "/opt/browsers")
    runner = LocalSandboxRunner(LocalBlobStore(tmp_path / "blobs"))
    assert runner._child_env(tmp_path / "home")["PLAYWRIGHT_BROWSERS_PATH"] == "/opt/browsers"
