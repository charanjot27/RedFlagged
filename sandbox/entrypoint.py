#!/usr/bin/env python3
"""Fargate entrypoint for one throwaway run.

    python entrypoint.py <kind>        # kind: link | tool | ... (or env CHECK_KIND)

Input:  TASK_JSON (the task itself) or TASK_URL (a one-time HTTPS address to read it from).
Output: report.json PUT to RESULT_PUT_URL; the video PUT to VIDEO_PUT_URL when one was recorded.
The container holds no AWS credentials: the one-time addresses are all it can write to.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIND_RE = re.compile(r"^[a-z]+$")
MAX_TASK_BYTES = 1024 * 1024
MAX_PROXY_LINES = 300
PROXY_ADDRESS = "127.0.0.1:8899"


def _https_only(url: str) -> str:
    if not url.startswith("https://"):
        raise ValueError("one-time addresses must use https")
    return url


def read_task() -> dict[str, object]:
    if os.environ.get("TASK_JSON"):
        return dict(json.loads(os.environ["TASK_JSON"]))
    request = urllib.request.Request(_https_only(os.environ["TASK_URL"]))  # noqa: S310 (https only)
    with urllib.request.urlopen(request, timeout=30) as resp:  # noqa: S310 (https only, checked above)
        return dict(json.loads(resp.read(MAX_TASK_BYTES)))


def put(url: str, data: bytes, content_type: str) -> None:
    request = urllib.request.Request(  # noqa: S310 (https only)
        _https_only(url), data=data, method="PUT", headers={"Content-Type": content_type}
    )
    with urllib.request.urlopen(request, timeout=60) as resp:  # noqa: S310 (https only, checked above)
        if resp.status >= 300:
            raise RuntimeError(f"upload failed with HTTP {resp.status}")


def start_proxy(log_path: Path) -> subprocess.Popen[bytes] | None:
    if os.environ.get("RF_PROXY"):
        return None  # a separate egress proxy service is configured
    proc = subprocess.Popen(
        [
            sys.executable,
            str(HERE / "proxy" / "logging_proxy.py"),
            "--listen",
            PROXY_ADDRESS,
            "--log",
            str(log_path),
        ],
        stdin=subprocess.DEVNULL,
    )
    time.sleep(0.5)
    os.environ["RF_PROXY"] = f"http://{PROXY_ADDRESS}"
    return proc


def main(argv: list[str]) -> int:
    kind = (argv[1] if len(argv) > 1 else os.environ.get("CHECK_KIND", "")).strip()
    script = HERE / f"taste_{kind}.py"
    if not KIND_RE.match(kind) or not script.exists():
        print(f"unknown check kind {kind!r}", file=sys.stderr)
        return 2
    task = read_task()
    timeout = int(str(task.get("timeout_seconds") or 90)) + 30

    with tempfile.TemporaryDirectory(prefix="rf-") as tmp:
        work = Path(tmp)
        (work / "task.json").write_text(json.dumps(task), encoding="utf-8")
        out = work / "out"
        out.mkdir()
        proxy_log = work / "proxy.jsonl"
        proxy = start_proxy(proxy_log)
        error = None
        try:
            subprocess.run(
                [sys.executable, str(script), "--task", str(work / "task.json"), "--out", str(out)],
                timeout=timeout,
                check=False,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            error = "time limit reached"
        finally:
            if proxy is not None:
                proxy.terminate()
                proxy.wait(timeout=10)

        report_path = out / "report.json"
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report = {"schema": f"{kind}-report/1", "error": error or "the run left no report"}
        if error and not report.get("error"):
            report["error"] = error
        if proxy_log.exists():
            report["proxy_log"] = [
                json.loads(line)
                for line in proxy_log.read_text(encoding="utf-8").splitlines()[:MAX_PROXY_LINES]
            ]

        video = next((out / name for name in ("video.mp4", "video.webm") if (out / name).exists()), None)
        if video is not None and os.environ.get("VIDEO_PUT_URL"):
            put(
                os.environ["VIDEO_PUT_URL"],
                video.read_bytes(),
                "video/mp4" if video.suffix == ".mp4" else "video/webm",
            )
            report["video"] = video.name
        else:
            report.pop("video", None)
        put(os.environ["RESULT_PUT_URL"], json.dumps(report).encode("utf-8"), "application/json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
