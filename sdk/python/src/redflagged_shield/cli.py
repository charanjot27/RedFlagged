"""``redflagged-shield``: run a program protected, scan files for secrets, check the setup, MCP server."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .api import ApiError, Client, default_server
from .detectors import SEVERITY_ORDER, scan_text
from .guard import covered_libraries

BOOT_DIR = Path(__file__).resolve().parent / "_boot"
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".tox", ".mypy_cache"}
MAX_FILE_BYTES = 2 * 1024 * 1024


def cmd_run(args: argparse.Namespace) -> int:
    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("Usage: redflagged-shield run [--block] -- python app.py", file=sys.stderr)
        return 2
    env = dict(os.environ)
    env["REDFLAGGED_SHIELD"] = "block" if args.block else env.get("REDFLAGGED_SHIELD") or "warn"
    if args.allow:
        env["REDFLAGGED_SHIELD_ALLOW"] = ",".join(args.allow)
    if args.check_destinations:
        env["REDFLAGGED_SHIELD_DESTINATIONS"] = "1"
    paths = [str(BOOT_DIR), str(BOOT_DIR.parent.parent)]
    if env.get("PYTHONPATH"):
        paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(paths)
    return subprocess.call(command, env=env)


def _files(root: Path) -> List[Path]:
    if root.is_file():
        return [root]
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            path = Path(dirpath) / name
            try:
                if path.stat().st_size <= MAX_FILE_BYTES:
                    out.append(path)
            except OSError:
                continue
    return out


def cmd_scan(args: argparse.Namespace) -> int:
    floor = SEVERITY_ORDER[args.min_severity]
    results = []
    for path in _files(Path(args.path)):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for finding in scan_text(text, str(path)):
            if SEVERITY_ORDER[finding.severity] >= floor:
                results.append(finding)
    if args.json:
        print(json.dumps([f.to_dict() for f in results], indent=2))
    else:
        for f in results:
            print(f"{f.severity.upper():6} {f.label:32} {f.preview:12} {f.where}")
        print(f"\n{len(results)} finding(s). Previews are shortened: no value is printed in full.")
    return 1 if any(f.severity == "high" for f in results) else 0


def cmd_doctor(args: argparse.Namespace) -> int:
    print(f"Red Flagged Shield {__version__} on Python {sys.version.split()[0]}")
    print("Watches: " + ", ".join(covered_libraries()))
    mode = (
        os.environ.get("REDFLAGGED_SHIELD") or "(not set: Shield is on only where your code calls protect())"
    )
    print(f"REDFLAGGED_SHIELD: {mode}")
    boot = "redflagged_shield_boot" in sys.modules or any(
        (Path(p) / "redflagged_shield.pth").exists() for p in sys.path if p
    )
    print(
        "Start-up hook (.pth): "
        + ("installed" if boot else "not found (use `redflagged-shield run` instead)")
    )
    server = default_server()
    try:
        Client(server, timeout=5).api_key()
        print(f"Red Flagged server: reachable at {server}")
    except ApiError as exc:
        print(f"Red Flagged server: not reachable ({exc}).")
        print("(Only needed for check_destinations and the MCP tools.)")
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp import serve

    serve()
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="redflagged-shield", description="See what your app is about to leak.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command_name", required=True)

    r = sub.add_parser("run", help="run a Python program with Shield on (no code changes)")
    r.add_argument("--block", action="store_true", help="refuse to send instead of warning")
    r.add_argument("--allow", action="append", default=[], help="a host that may receive sensitive data")
    r.add_argument("--check-destinations", action="store_true", help="ask Red Flagged about unknown hosts")
    r.add_argument("command", nargs=argparse.REMAINDER)
    r.set_defaults(fn=cmd_run)

    s = sub.add_parser("scan", help="scan files for secrets and personal data")
    s.add_argument("path", nargs="?", default=".")
    s.add_argument("--min-severity", choices=["low", "medium", "high"], default="medium")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_scan)

    d = sub.add_parser("doctor", help="show what Shield watches and whether the server is reachable")
    d.set_defaults(fn=cmd_doctor)

    m = sub.add_parser("mcp", help="MCP server for AI agents (stdio)")
    m.set_defaults(fn=cmd_mcp)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = parser().parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
