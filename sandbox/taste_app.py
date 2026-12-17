#!/usr/bin/env python3
"""Read an Android app file inside the throwaway container. The app is never run.

Usage:  python sandbox/taste_app.py --task task.json --out OUTDIR      -> writes OUTDIR/report.json

Task inputs: one of ``blob_b64`` / ``blob_path`` / ``blob_url``. Memory, CPU time and file size are
capped with setrlimit before the file is touched, because app files can be built to crash scanners.
"""

from __future__ import annotations

import argparse
import base64
import json
import resource
import sys
import urllib.request
from pathlib import Path
from typing import Any

try:
    from redflagged.adapters.apk_reader import ApkError, read_apk
except ImportError:  # running from a checkout without the package installed
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from redflagged.adapters.apk_reader import ApkError, read_apk

MAX_BYTES = 100 * 1024 * 1024


def _limit_resources(cpu_seconds: int) -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 5))
    resource.setrlimit(resource.RLIMIT_AS, (2 * 1024**3, 2 * 1024**3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (10 * 1024 * 1024, 10 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _load(inputs: dict[str, Any]) -> bytes:
    if inputs.get("blob_b64"):
        return base64.b64decode(inputs["blob_b64"])
    if inputs.get("blob_path"):
        return Path(inputs["blob_path"]).read_bytes()
    url = str(inputs.get("blob_url") or "")
    if url.startswith("https://"):
        with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310 - https only, one-time address
            return bytes(resp.read(MAX_BYTES + 1))
    raise ValueError("task has no app file (blob_b64, blob_path or an https blob_url)")


def taste(task: dict[str, Any]) -> dict[str, Any]:
    _limit_resources(int(task.get("timeout_seconds") or 60))
    try:
        data = _load(task.get("inputs") or {})
        if len(data) > MAX_BYTES:
            return {"error": "file is larger than 100 MB"}
        return {"error": None, "app": read_apk(data).to_dict()}
    except (ApkError, ValueError, OSError) as exc:
        return {"error": str(exc)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read an Android app without running it.")
    parser.add_argument("--task", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    task = json.loads(Path(args.task).read_text())
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        report = taste(task)
    except MemoryError:
        report = {"error": "the app file used too much memory to read"}
    except Exception as exc:  # a crash must never look like a clean result
        report = {"error": f"{type(exc).__name__}: {exc}"}
    (out / "report.json").write_text(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
