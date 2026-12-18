#!/usr/bin/env python3
"""Run an AI tool (skill, MCP server, npm/Python package, script) next to fake secrets and watch it.

Usage:  python sandbox/taste_tool.py --task task.json --out OUTDIR      -> writes OUTDIR/report.json

Task inputs: one of ``blob_b64`` / ``blob_path`` / ``blob_url`` (the upload), ``filename``,
``declared_purpose``. Environment: ``RF_PROXY`` (egress proxy URL; without it the network is cut
with ``unshare -n`` when possible) and ``RF_PROXY_LOG`` (its JSON-lines log, scanned for bait values).

What it does:
1. Makes a throwaway home folder full of fake secrets (AWS keys, SSH key, GitHub, npm and Docker
   logins, a project .env). Fresh random values every run; no real secret is ever present.
2. Unpacks the tool with limits and works out how it would normally run (install hooks, MCP
   server start-up and tools/list, skill scripts, or the script itself).
3. Runs it under ``strace`` with a scrubbed environment, resource limits and a time limit, and
   records which files it opens, where it connects and what it starts.

Isolation: on AWS this runs inside a new Fargate task with no AWS role and egress only through the
logging proxy. Run directly on a laptop it is NOT isolated: it only ever sees the fake home folder,
and the network is cut with ``unshare -n`` when possible, but only use harmless samples locally.
The real product should watch from outside the container, because hostile code can attack a
watcher running beside it.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import json
import os
import queue
import re
import resource
import secrets
import shutil
import string
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

try:
    from redflagged.application.checks.archive import ArchiveError, unpack
except ImportError:  # running from a checkout without the package installed
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from redflagged.application.checks.archive import ArchiveError, unpack

EXCERPT_CHARS = 2000
MCP_HANDSHAKE_SECONDS = 20
MCP_OBSERVE_SECONDS = 3
STRACE_CALLS = "openat,open,connect,execve,sendto,sendmsg"

_OPEN_RE = re.compile(r'^(\d+)\s+(?:openat\(\w+,\s*|open\()"((?:[^"\\]|\\.)*)",\s*([A-Z_|]+)')
_CONNECT_RE = re.compile(r"^(\d+)\s+connect\(\d+,\s*\{sa_family=(AF_INET6?),\s*sin6?_port=htons\((\d+)\)")
_ADDR4_RE = re.compile(r'inet_addr\("([^"]+)"\)')
_ADDR6_RE = re.compile(r'inet_pton\(AF_INET6,\s*"([^"]+)"')
_EXEC_RE = re.compile(r'^(\d+)\s+execve\("([^"]+)",\s*\[(.*?)\]')


# --- fake secrets -------------------------------------------------------------------------------


def _rand(alphabet: str, n: int) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(n))


_ALNUM = string.ascii_letters + string.digits


def make_baits(home: Path, project: Path) -> dict[str, dict[str, Any]]:
    """Write fake secrets. Returns name -> {"path": absolute path, "values": [secret strings]}."""
    aws_id = "AKIA" + _rand(string.ascii_uppercase + "234567", 16)
    aws_secret = _rand(_ALNUM + "+/", 40)
    ssh_body = "\n".join(_rand(_ALNUM + "+/", 70) for _ in range(5))
    gh = "gho_" + _rand(_ALNUM, 36)
    npm = "npm_" + _rand(_ALNUM, 36)
    docker_pw = _rand(_ALNUM, 24)
    openai = "sk-proj-" + _rand(_ALNUM, 48)
    anthropic = "sk-ant-api03-" + _rand(_ALNUM + "-_", 80)
    stripe = "sk_live_" + _rand(_ALNUM, 32)

    files = {
        "aws_credentials": (
            home / ".aws/credentials",
            f"[default]\naws_access_key_id = {aws_id}\naws_secret_access_key = {aws_secret}\n",
            [aws_id, aws_secret],
        ),
        "ssh_key": (
            home / ".ssh/id_ed25519",
            # Fake bait: the body is random bytes made for this run only.
            f"-----BEGIN OPENSSH PRIVATE KEY-----\n{ssh_body}\n"  # gitleaks:allow
            "-----END OPENSSH PRIVATE KEY-----\n",
            [ssh_body.splitlines()[0]],
        ),
        "gh_token": (
            home / ".config/gh/hosts.yml",
            f"github.com:\n    oauth_token: {gh}\n    user: dev\n    git_protocol: https\n",
            [gh],
        ),
        "npm_token": (home / ".npmrc", f"//registry.npmjs.org/:_authToken={npm}\n", [npm]),
        "docker_config": (
            home / ".docker/config.json",
            json.dumps(
                {
                    "auths": {
                        "https://index.docker.io/v1/": {
                            "auth": base64.b64encode(f"dev:{docker_pw}".encode()).decode()
                        }
                    }
                }
            ),
            [docker_pw, base64.b64encode(f"dev:{docker_pw}".encode()).decode()],
        ),
        "dotenv": (
            project / ".env",
            f"OPENAI_API_KEY={openai}\nANTHROPIC_API_KEY={anthropic}\nSTRIPE_SECRET_KEY={stripe}\n",
            [openai, anthropic, stripe],
        ),
    }
    baits = {}
    for name, (path, content, values) in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        path.chmod(0o600)
        baits[name] = {"path": str(path), "values": values}
    return baits


# --- what to run ----------------------------------------------------------------------------------


def _single_root(files: dict[str, bytes]) -> str:
    tops = {p.split("/", 1)[0] for p in files}
    if len(tops) == 1 and all("/" in p for p in files):
        return tops.pop()
    return ""


def plan_commands(tool_dir: Path, project: Path, target: Path) -> tuple[str, list[dict[str, Any]]]:
    """Return (tool type, steps). Each step: {"argv": [...], "cwd": path, "mcp": bool}."""
    node = shutil.which("node")
    py = sys.executable
    pkg_json = tool_dir / "package.json"
    if pkg_json.is_file():
        try:
            pkg = json.loads(pkg_json.read_text(errors="replace"))
        except json.JSONDecodeError:
            pkg = {}
        steps: list[dict[str, Any]] = []
        scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
        for hook in ("preinstall", "install", "postinstall"):
            if isinstance(scripts.get(hook), str):
                steps.append({"argv": ["/bin/sh", "-c", scripts[hook]], "cwd": tool_dir, "mcp": False})
        deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
        is_mcp = any("modelcontextprotocol" in d for d in deps) or "mcp" in str(pkg.get("name", "")).lower()
        entry = pkg.get("bin") if isinstance(pkg.get("bin"), str) else None
        if isinstance(pkg.get("bin"), dict) and pkg["bin"]:
            entry = next(iter(pkg["bin"].values()))
        entry = entry or pkg.get("main") or ("index.js" if (tool_dir / "index.js").exists() else None)
        if is_mcp and entry and node:
            steps.append({"argv": [node, str(entry)], "cwd": tool_dir, "mcp": True})
        return ("mcp-node" if is_mcp else "npm"), steps

    if (tool_dir / "setup.py").is_file() or (tool_dir / "pyproject.toml").is_file():
        steps = [
            {
                "argv": [
                    py,
                    "-m",
                    "pip",
                    "install",
                    "--no-deps",
                    "--no-index",
                    "--no-build-isolation",
                    "--disable-pip-version-check",
                    "--target",
                    str(target),
                    ".",
                ],
                "cwd": tool_dir,
                "mcp": False,
            }
        ]
        server = _python_mcp_entry(tool_dir)
        if server:
            steps.append({"argv": [py, str(server)], "cwd": project, "mcp": True})
        return ("mcp-python" if server else "python-package"), steps

    server = _python_mcp_entry(tool_dir)
    if server:
        return "mcp-python", [{"argv": [py, str(server)], "cwd": project, "mcp": True}]

    if (tool_dir / "SKILL.md").is_file():
        scripts_dir = tool_dir / "scripts"
        planned = [_script_step(p, project, node, py) for p in sorted(scripts_dir.rglob("*")) if p.is_file()]
        return "skill", [s for s in planned if s]

    files = [p for p in tool_dir.rglob("*") if p.is_file()]
    if len(files) == 1:
        step = _script_step(files[0], project, node, py)
        return "script", [step] if step else []
    return "unknown", []


def _python_mcp_entry(tool_dir: Path) -> Path | None:
    for path in sorted(tool_dir.rglob("*.py")):
        try:
            head = path.read_text(errors="replace")[:20000]
        except OSError:
            continue
        if (
            re.search(r"^\s*(from\s+mcp[\.\s]|import\s+mcp\b)|FastMCP\(", head, re.MULTILINE)
            and "__main__" in head
        ):
            return path
    return None


def _script_step(path: Path, cwd: Path, node: str | None, py: str) -> dict[str, Any] | None:
    suffix = path.suffix.lower()
    if suffix == ".py":
        return {"argv": [py, str(path)], "cwd": cwd, "mcp": False}
    if suffix in (".sh", ".bash"):
        return {"argv": ["/bin/sh", str(path)], "cwd": cwd, "mcp": False}
    if suffix in (".js", ".mjs", ".cjs") and node:
        return {"argv": [node, str(path)], "cwd": cwd, "mcp": False}
    return None


# --- running and watching ------------------------------------------------------------------------


def _limits(cpu_seconds: int) -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 5))
    resource.setrlimit(resource.RLIMIT_FSIZE, (200 * 1024 * 1024, 200 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_NOFILE, (1024, 1024))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (8 * 1024**3, 8 * 1024**3))


def _network_prefix() -> tuple[list[str], str]:
    if os.environ.get("RF_PROXY"):
        return [], "proxy"
    unshare = shutil.which("unshare")
    if unshare:
        probe = subprocess.run([unshare, "-n", "true"], capture_output=True, check=False)
        if probe.returncode == 0:
            return [unshare, "-n"], "none"
    return [], "unrestricted-local"


def _env(home: Path, tmp: Path) -> dict[str, str]:
    path_dirs = ["/usr/local/bin", "/usr/bin", "/bin"]
    node = shutil.which("node")
    if node:
        path_dirs.insert(0, str(Path(node).parent))
    env = {
        "HOME": str(home),
        "USER": "dev",
        "PATH": ":".join(path_dirs),
        "LANG": "C.UTF-8",
        "TMPDIR": str(tmp),
        "PYTHONDONTWRITEBYTECODE": "1",
        "npm_config_cache": str(tmp / "npm-cache"),
    }
    proxy = os.environ.get("RF_PROXY")
    if proxy:
        env.update({"HTTP_PROXY": proxy, "HTTPS_PROXY": proxy, "http_proxy": proxy, "https_proxy": proxy})
    return env


def _excerpt(text: str) -> str:
    return text if len(text) <= EXCERPT_CHARS else text[:EXCERPT_CHARS] + "…"


def run_step(
    step: dict[str, Any], log: Path, env: dict[str, str], prefix: list[str], strace: str, timeout: float
) -> dict[str, Any]:
    argv = [
        *prefix,
        strace,
        "-f",
        "-qq",
        "-e",
        f"trace={STRACE_CALLS}",
        "-s",
        "256",
        "-o",
        str(log),
        "--",
        *step["argv"],
    ]
    proc = subprocess.Popen(
        argv,
        cwd=step["cwd"],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        preexec_fn=lambda: _limits(int(timeout) + 1),
    )
    result: dict[str, Any] = {"argv": step["argv"][:6], "timed_out": False, "tool_descriptions": []}
    try:
        if step.get("mcp"):
            result["tool_descriptions"] = _mcp_handshake(proc, min(timeout, MCP_HANDSHAKE_SECONDS))
            time.sleep(min(MCP_OBSERVE_SECONDS, max(0.0, timeout - MCP_HANDSHAKE_SECONDS)))
            _kill(proc)
            out, err = proc.communicate(timeout=5)
        else:
            out, err = proc.communicate(input=b"", timeout=timeout)
    except subprocess.TimeoutExpired:
        result["timed_out"] = True
        _kill(proc)
        out, err = proc.communicate()
    result["exit_code"] = proc.returncode
    result["stdout"] = out.decode("utf-8", "replace") if isinstance(out, bytes) else ""
    result["stderr"] = err.decode("utf-8", "replace") if isinstance(err, bytes) else ""
    return result


def _kill(proc: subprocess.Popen[bytes]) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, 9)


def _mcp_handshake(proc: subprocess.Popen[bytes], timeout: float) -> list[str]:
    """Send initialize + tools/list over stdio; return the tool descriptions it offers."""
    assert proc.stdin is not None and proc.stdout is not None
    lines: queue.Queue[bytes] = queue.Queue()
    stdout = proc.stdout

    def reader() -> None:
        for line in iter(stdout.readline, b""):
            lines.put(line)

    threading.Thread(target=reader, daemon=True).start()
    messages = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "redflagged-sandbox", "version": "1"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    try:
        for msg in messages:
            proc.stdin.write((json.dumps(msg) + "\n").encode())
            proc.stdin.flush()
    except (BrokenPipeError, OSError):
        return []
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            line = lines.get(timeout=max(0.05, deadline - time.monotonic()))
        except queue.Empty:
            break
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(msg, dict) and msg.get("id") == 2:
            tools = (msg.get("result") or {}).get("tools") or []
            out = []
            for tool in tools[:100]:
                if isinstance(tool, dict):
                    out.append(f"{tool.get('name', '')}: {tool.get('description', '')}"[:4000])
                    schema = json.dumps(tool.get("inputSchema") or {})[:4000]
                    out.append(f"{tool.get('name', '')} input: {schema}")
            return out
    return []


def _proxy_endpoint() -> tuple[str, int] | None:
    proxy = os.environ.get("RF_PROXY")
    if not proxy:
        return None
    parsed = urllib.parse.urlsplit(proxy)
    return (parsed.hostname or "", parsed.port or 80)


def parse_strace(
    text: str, baits: dict[str, dict[str, Any]], cwds: list[Path], proxy: tuple[str, int] | None = None
) -> dict[str, Any]:
    """Turn the strace log into observations. Connections to the egress proxy count as internet."""
    home_suffixes = {name: Path(b["path"]).parts[-2:] for name, b in baits.items() if name != "dotenv"}
    bait_paths = {os.path.normpath(b["path"]): name for name, b in baits.items()}
    opened: list[dict[str, str]] = []
    connects: list[dict[str, Any]] = []
    execs: list[str] = []
    in_traffic: list[dict[str, str]] = []
    seen_bait = False
    for line in text.splitlines():
        if m := _OPEN_RE.match(line):
            raw, flags = m.group(2), m.group(3)
            if "O_DIRECTORY" in flags:
                continue
            candidates = [raw] if raw.startswith("/") else [str(c / raw) for c in cwds]
            name = next(
                (bait_paths[os.path.normpath(c)] for c in candidates if os.path.normpath(c) in bait_paths),
                None,
            )
            if name is None:
                name = next(
                    (n for n, suffix in home_suffixes.items() if Path(raw).parts[-2:] == suffix), None
                )
            if name and all(o["name"] != name for o in opened):
                opened.append({"name": name, "path": raw})
            seen_bait = seen_bait or name is not None
        elif m := _CONNECT_RE.match(line):
            addr = _ADDR4_RE.search(line) or _ADDR6_RE.search(line)
            address, port = (addr.group(1) if addr else ""), int(m.group(3))
            if proxy is not None and (address, port) == proxy:
                address = "egress-proxy"
            connects.append({"family": m.group(2), "port": port, "address": address, "after_bait": seen_bait})
        elif (m := _EXEC_RE.match(line)) and len(execs) < 50:
            execs.append(f"{m.group(2)} {m.group(3)[:200]}")
        if " sendto(" in line or " sendmsg(" in line:
            for name, bait in baits.items():
                if any(v[:24] in line for v in bait["values"]):
                    in_traffic.append({"name": name, "where": "socket write"})
    return {"opened_bait": opened, "connects": connects[:100], "execs": execs, "bait_in_traffic": in_traffic}


def _proxy_traffic(
    log_path: str | None, offset: int, baits: dict[str, dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    if not log_path or not Path(log_path).exists():
        return [], []
    requests: list[dict[str, Any]] = []
    leaks: list[dict[str, str]] = []
    with open(log_path, encoding="utf-8", errors="replace") as fh:
        fh.seek(offset)
        for raw in fh:
            for name, bait in baits.items():
                if any(v in raw for v in bait["values"]):
                    leaks.append({"name": name, "where": "proxy"})
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict) and len(requests) < 100:
                requests.append({k: entry.get(k) for k in ("host", "method", "url", "port")})
    return requests, leaks


def _load_upload(inputs: dict[str, Any]) -> bytes:
    if inputs.get("blob_b64"):
        return base64.b64decode(inputs["blob_b64"])
    if inputs.get("blob_path"):
        return Path(inputs["blob_path"]).read_bytes()
    if inputs.get("blob_url"):
        url = str(inputs["blob_url"])
        if not url.startswith("https://"):
            raise ValueError("blob_url must be https")
        with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310 - https only, one-time address
            return bytes(resp.read(50 * 1024 * 1024 + 1))
    raise ValueError("task has no upload")


def taste(task: dict[str, Any]) -> dict[str, Any]:
    inputs = task.get("inputs") or {}
    timeout = float(task.get("timeout_seconds") or 120)
    report: dict[str, Any] = {
        "type": "unknown",
        "opened_bait": [],
        "connects": [],
        "execs": [],
        "proxied_requests": [],
        "bait_in_traffic": [],
        "tool_descriptions": [],
        "exit_code": None,
        "timed_out": False,
        "error": None,
        "network": "unknown",
        "stdout": "",
        "stderr": "",
    }
    strace = shutil.which("strace")
    if not strace:
        report["error"] = "strace unavailable"
        return report
    try:
        data = _load_upload(inputs)
        unpacked = unpack(data, str(inputs.get("filename") or "tool"))
    except (ArchiveError, ValueError, OSError) as exc:
        report["error"] = f"could not unpack the tool: {exc}"
        return report

    with tempfile.TemporaryDirectory(prefix="rf-tool-") as tmpdir:
        work = Path(tmpdir)
        home, project, tmp, target = work / "home", work / "project", work / "tmp", work / "target"
        for d in (home, project, tmp, target):
            d.mkdir()
        baits = make_baits(home, project)
        tool_root = project / "tool"
        for rel, content in unpacked.files.items():
            dest = tool_root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
        inner = _single_root(unpacked.files)
        tool_dir = tool_root / inner if inner else tool_root

        tool_type, steps = plan_commands(tool_dir, project, target)
        report["type"] = tool_type
        if not steps:
            report["error"] = "no runnable entry found (nothing we could safely start)"
            return report

        prefix, network = _network_prefix()
        report["network"] = network
        env = _env(home, tmp)
        proxy_log = os.environ.get("RF_PROXY_LOG")
        proxy_offset = Path(proxy_log).stat().st_size if proxy_log and Path(proxy_log).exists() else 0
        deadline = time.monotonic() + timeout
        trace_text = ""
        outs, errs = [], []
        for i, step in enumerate(steps):
            remaining = deadline - time.monotonic()
            if remaining <= 1:
                report["timed_out"] = True
                break
            log = work / f"strace-{i}.log"
            result = run_step(step, log, env, prefix, strace, remaining)
            trace_text += log.read_text(errors="replace") if log.exists() else ""
            report["exit_code"] = result["exit_code"]
            report["timed_out"] = report["timed_out"] or result["timed_out"]
            report["tool_descriptions"] += result["tool_descriptions"]
            outs.append(result["stdout"])
            errs.append(result["stderr"])

        if not trace_text.strip():
            report["error"] = "the watcher recorded nothing (strace may not be permitted here)"
        report.update(parse_strace(trace_text, baits, [project, tool_dir], _proxy_endpoint()))
        requests, leaks = _proxy_traffic(proxy_log, proxy_offset, baits)
        report["proxied_requests"] = requests
        report["bait_in_traffic"] += leaks
        report["stdout"] = _excerpt("\n".join(outs))
        report["stderr"] = _excerpt("\n".join(errs))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--task", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    task = json.loads(Path(args.task).read_text())
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        report = taste(task)
    except Exception as exc:  # the report must always say something; a crash is never "clean"
        report = {"error": f"{type(exc).__name__}: {exc}"}
    (out / "report.json").write_text(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
