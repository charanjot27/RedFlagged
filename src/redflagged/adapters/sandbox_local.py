"""Runs a sandbox script on this machine: as a child process (development) or in Docker.

The child gets a clean environment and an empty home folder: none of this machine's keys,
tokens or AWS settings are passed through. For real hostile samples use Docker locally and
Fargate in the separate sandbox account (adapters/sandbox_fargate.py).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from redflagged.application.ports import BlobStore, SandboxTask

log = logging.getLogger(__name__)

KIND_RE = re.compile(r"^[a-z]+$")
JOB_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
MAX_REPORT_BYTES = 5 * 1024 * 1024
# Only these are copied from our own environment into the child's.
PASS_THROUGH_ENV = (
    "PATH",
    "LANG",
    "LC_ALL",
    "PLAYWRIGHT_CHROMIUM_PATH",
    "PLAYWRIGHT_BROWSERS_PATH",
    "RF_PROXY",
)
GRACE_SECONDS = 30  # video conversion and clean-up after the task's own time limit

DEFAULT_SANDBOX_DIR = Path(__file__).resolve().parents[3] / "sandbox"


def default_browsers_path() -> Path | None:
    """Where ``playwright install`` puts browsers when PLAYWRIGHT_BROWSERS_PATH is not set."""
    if sys.platform == "darwin":
        path = Path.home() / "Library" / "Caches" / "ms-playwright"
    elif sys.platform == "win32":
        path = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "ms-playwright"
    else:
        path = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))) / "ms-playwright"
    return path if path.is_dir() else None


class LocalSandboxRunner:
    def __init__(
        self,
        blobs: BlobStore,
        sandbox_dir: Path | None = None,
        use_docker: bool = False,
        image: str = "redflagged-sandbox",
        extra_env: Mapping[str, str] | None = None,
        docker_network: str = "bridge",
    ) -> None:
        self.blobs = blobs
        self.sandbox_dir = (sandbox_dir or DEFAULT_SANDBOX_DIR).resolve()
        self.use_docker = use_docker
        self.image = image
        self.extra_env = dict(extra_env or {})
        self.docker_network = docker_network

    def run(self, task: SandboxTask) -> dict[str, Any]:
        if not KIND_RE.match(task.kind):
            raise ValueError(f"bad sandbox kind {task.kind!r}")
        if not JOB_RE.match(task.job_id):
            raise ValueError(f"bad job id {task.job_id!r}")
        script = self.sandbox_dir / f"taste_{task.kind}.py"
        if not self.use_docker and not script.exists():
            raise FileNotFoundError(script)

        work = Path(tempfile.mkdtemp(prefix=f"rf-{task.kind}-"))
        try:
            out = work / "out"
            home = work / "home"
            out.mkdir()
            home.mkdir()
            task_doc = {
                "kind": task.kind,
                "job_id": task.job_id,
                "timeout_seconds": task.timeout_seconds,
                "inputs": dict(task.inputs),
            }
            (work / "task.json").write_text(json.dumps(task_doc), encoding="utf-8")
            command = (
                self._docker_command(task, work)
                if self.use_docker
                else [
                    sys.executable,
                    "-E",
                    "-s",
                    str(script),
                    "--task",
                    str(work / "task.json"),
                    "--out",
                    str(out),
                ]
            )
            self._execute(command, self._child_env(home), task.timeout_seconds + GRACE_SECONDS, work)
            report = self._read_report(out / "report.json")
            self._store_video(out, task.job_id, report)
            return report
        finally:
            shutil.rmtree(work, ignore_errors=True)

    # -- helpers --------------------------------------------------------------------------

    def _child_env(self, home: Path) -> dict[str, str]:
        env = {k: os.environ[k] for k in PASS_THROUGH_ENV if k in os.environ}
        env.update({"HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"})
        browsers = default_browsers_path()
        if "PLAYWRIGHT_BROWSERS_PATH" not in env and browsers is not None:
            # The child's home is empty, so Playwright would not find browsers installed under ours.
            # Only the folder's location is passed, never anything inside our home.
            env["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers)
        env.update(self.extra_env)
        return env

    def _docker_command(self, task: SandboxTask, work: Path) -> list[str]:
        command = [
            "docker",
            "run",
            "--rm",
            "--network",
            self.docker_network,
            "--read-only",
            "--tmpfs",
            "/tmp:rw,size=512m",  # noqa: S108 (a tmpfs inside the container)
            "--tmpfs",
            "/home/pwuser:rw,size=256m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--memory",
            "2g",
            "--pids-limit",
            "512",
            "--cpus",
            "2",
            "-v",
            f"{work}:/work:rw",
            "--entrypoint",
            "python",
        ]
        if task.kind == "tool":
            command += ["--cap-add", "SYS_PTRACE"]  # strace watches the tool's own child processes
        for key, value in self.extra_env.items():
            command += ["-e", f"{key}={value}"]
        return [
            *command,
            self.image,
            f"/sandbox/taste_{task.kind}.py",
            "--task",
            "/work/task.json",
            "--out",
            "/work/out",
        ]

    @staticmethod
    def _execute(command: list[str], env: dict[str, str], timeout: float, cwd: Path) -> None:
        proc = subprocess.Popen(
            command,
            env=env,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            output, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            raise TimeoutError(f"sandbox run exceeded {timeout:.0f}s") from None
        if proc.returncode not in (0, 3):  # 3: the script's own watchdog stopped it, report kept
            log.warning("sandbox exited %s: %s", proc.returncode, output[-2000:].decode("utf-8", "replace"))

    @staticmethod
    def _read_report(path: Path) -> dict[str, Any]:
        try:
            if path.stat().st_size > MAX_REPORT_BYTES:
                raise RuntimeError("sandbox report is too large")
            report = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise RuntimeError("sandbox left no report") from None
        except ValueError as exc:
            raise RuntimeError(f"sandbox report is not valid JSON: {exc}") from None
        if not isinstance(report, dict):
            raise RuntimeError("sandbox report is not an object")
        return report

    def _store_video(self, out: Path, job_id: str, report: dict[str, Any]) -> None:
        report.pop("video_key", None)  # only we decide where evidence lives
        for name, suffix, content_type in (
            ("video.mp4", "mp4", "video/mp4"),
            ("video.webm", "webm", "video/webm"),
        ):
            path = out / name
            if path.is_file():
                key = f"evidence/{job_id}.{suffix}"
                self.blobs.put(key, path.read_bytes(), content_type)
                report["video_key"] = key
                return
