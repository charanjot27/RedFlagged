"""``redflagged-guard``: give an AI coding agent a copy of your project with fake secrets.

    redflagged-guard scan PATH [--json]
    redflagged-guard prepare PATH --out COPY [--policy policy.json|policy.cedar]
    redflagged-guard run --session ID --policy FILE [--image IMG] [--env NAME] [--dry-run] -- AGENT_CMD...
    redflagged-guard review --session ID
    redflagged-guard apply --session ID [--yes]

Nothing is uploaded anywhere. Real secrets stay in ~/.redflagged/guard/<id>/map.json (0600).
"""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from redflagged.guard.detect import scan_path
from redflagged.guard.policy import PolicyError, load_policy
from redflagged.guard.session import GuardError, Session, apply, prepare, review

DEFAULT_IMAGE = "node:22-bookworm-slim"
PROXY_IMAGE = "redflagged-guard-proxy"
PROXY_PORT = 3128


def _cmd_scan(args: argparse.Namespace) -> int:
    findings = scan_path(Path(args.path))
    if args.json:
        print(json.dumps([f.public() for f in findings], indent=2))
    else:
        for f in findings:
            print(f"{f.path}:{f.line}  {f.rule_id}  {f.public()['preview']}  [{f.source}]")
        print(f"{len(findings)} secret(s) found.")
    return 1 if findings else 0


def _cmd_prepare(args: argparse.Namespace) -> int:
    session = prepare(Path(args.path), Path(args.out), args.policy)
    fakes = sum(len(v) for v in session.placements.values())
    print(f"Session {session.session_id}: copy ready at {session.copy}")
    print(
        f"  {fakes} secret(s) swapped for fakes in {len(session.placements)} file(s); "
        f"{len(session.skipped)} file(s) left out by policy."
    )
    print(f"Next: redflagged-guard run --session {session.session_id} --policy POLICY -- <agent command>")
    return 0


def docker_commands(
    session: Session, policy_file: Path, image: str, env_names: list[str], agent_cmd: list[str]
) -> tuple[list[list[str]], list[list[str]]]:
    """Return (setup + run commands, cleanup commands)."""
    sid = session.session_id
    internal, proxy = f"rfg-{sid}-internal", f"rfg-{sid}-proxy"
    proxy_url = f"http://{proxy}:{PROXY_PORT}"
    setup = [
        ["docker", "network", "create", "--internal", internal],
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            proxy,
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "-v",
            f"{policy_file.resolve()}:/policy/{policy_file.name}:ro",
            PROXY_IMAGE,
            "--policy",
            f"/policy/{policy_file.name}",
            "--listen",
            f"0.0.0.0:{PROXY_PORT}",
        ],
        ["docker", "network", "connect", internal, proxy],
    ]
    run = [
        "docker",
        "run",
        "--rm",
        "-it",
        "--network",
        internal,
        "--read-only",
        "--tmpfs",
        "/tmp:rw,size=512m",  # noqa: S108 - a tmpfs inside the container
        "--tmpfs",
        "/root:rw,size=256m",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "512",
        "-v",
        f"{Path(session.copy).resolve()}:/work:rw",
        "-w",
        "/work",
    ]
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        run += ["-e", f"{var}={proxy_url}"]
    for name in env_names:
        run += ["-e", name]  # value is taken from your shell; it is never printed
    run += [image, *agent_cmd]
    cleanup = [["docker", "rm", "-f", proxy], ["docker", "network", "rm", internal]]
    return [*setup, run], cleanup


def _cmd_run(args: argparse.Namespace) -> int:
    session = Session.load(args.session)
    load_policy(args.policy)  # fail early on a bad policy
    agent_cmd = [a for a in args.agent_cmd if a != "--"]
    if not agent_cmd:
        print(
            "Give the agent command after --, for example: -- <your AI coding agent command>", file=sys.stderr
        )
        return 2
    commands, cleanup = docker_commands(session, Path(args.policy), args.image, args.env, agent_cmd)
    if args.dry_run:
        for cmd in commands + cleanup:
            print(shlex.join(cmd))
        return 0
    if not shutil.which("docker"):
        print(
            "Docker is required: the agent runs in a container that can only see the copy.\n"
            "Install Docker Desktop (macOS/Windows) or Docker Engine (Linux), then try again.",
            file=sys.stderr,
        )
        return 2
    image_check = subprocess.run(
        ["docker", "image", "inspect", PROXY_IMAGE], capture_output=True, check=False
    )
    if image_check.returncode != 0:
        print(
            f"Build the proxy image first:\n  docker build -f guard/Dockerfile.proxy -t {PROXY_IMAGE} .",
            file=sys.stderr,
        )
        return 2
    try:
        for cmd in commands:
            proc = subprocess.run(cmd, check=False)
            if proc.returncode != 0 and cmd is not commands[-1]:
                print(f"failed: {shlex.join(cmd)}", file=sys.stderr)
                return proc.returncode
        print(f"\nAgent finished. Review its changes: redflagged-guard review --session {session.session_id}")
        return 0
    finally:
        for cmd in cleanup:
            subprocess.run(cmd, capture_output=True, check=False)


def _print_review(plan_changed: list[str], plan_added: list[str], plan_deleted: list[str]) -> None:
    for label, items in (("changed", plan_changed), ("added", plan_added), ("deleted", plan_deleted)):
        for rel in items:
            print(f"  {label:8} {rel}")


def _cmd_review(args: argparse.Namespace) -> int:
    session = Session.load(args.session)
    plan = review(session)
    if plan.diff:
        print(plan.diff)
    _print_review(plan.changed, plan.added, plan.deleted)
    for rel in plan.conflicts:
        print(f"  CONFLICT {rel}: changed in your project since the copy was made; it will not be applied")
    for warning in plan.warnings:
        print(f"  WARNING  {warning}")
    if not (plan.changed or plan.added or plan.deleted):
        print("No changes.")
    return 0


def _cmd_apply(args: argparse.Namespace) -> int:
    session = Session.load(args.session)
    plan = review(session)
    if not (plan.changed or plan.added or plan.deleted):
        print("No changes to apply.")
        return 0
    _print_review(plan.changed, plan.added, plan.deleted)
    for warning in plan.warnings:
        print(f"  WARNING  {warning}")
    if not args.yes:
        if not sys.stdin.isatty():
            print("Run again with --yes to apply.", file=sys.stderr)
            return 2
        if input(f"Apply these changes to {session.source}? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing applied.")
            return 1
    result = apply(session, plan)
    written, removed, skipped = len(result.written), len(result.removed), len(result.skipped)
    print(f"Applied: {written} written, {removed} removed, {skipped} skipped.")
    for rel in result.skipped:
        print(f"  skipped  {rel}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="redflagged-guard", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("scan", help="find secrets in a project")
    p.add_argument("path")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_scan)

    p = sub.add_parser("prepare", help="make a copy with fake secrets")
    p.add_argument("path")
    p.add_argument("--out", required=True)
    p.add_argument("--policy")
    p.set_defaults(func=_cmd_prepare)

    p = sub.add_parser("run", help="run the agent in Docker on the copy")
    p.add_argument("--session", required=True)
    p.add_argument("--policy", required=True)
    p.add_argument("--image", default=DEFAULT_IMAGE)
    p.add_argument(
        "--env",
        action="append",
        default=[],
        metavar="NAME",
        help="pass this environment variable (e.g. the agent's own API key) into the container",
    )
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("agent_cmd", nargs=argparse.REMAINDER)
    p.set_defaults(func=_cmd_run)

    p = sub.add_parser("review", help="show what the agent changed")
    p.add_argument("--session", required=True)
    p.set_defaults(func=_cmd_review)

    p = sub.add_parser("apply", help="copy the changes back, with real secrets restored")
    p.add_argument("--session", required=True)
    p.add_argument("--yes", action="store_true")
    p.set_defaults(func=_cmd_apply)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (GuardError, PolicyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
