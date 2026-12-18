"""Component 9: AI tool check (skills, MCP servers, packages, scripts).

* ``tool_text``: reads the files without running anything, looking for orders hidden for the AI
  (prompt injection, tool poisoning), secret grabbing code and install hooks.
* ``tool``: runs the tool in a throwaway computer full of fake secrets and watches which ones it
  opens and where it connects. Opening a secret it does not need is PROOF.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from redflagged.application.checks.archive import ArchiveError, unpack
from redflagged.application.ports import BlobStore, SandboxRunner, SandboxTask
from redflagged.domain.evidence import CheckResult, Evidence, Strength
from redflagged.domain.items import CheckName, Item

MAX_SCAN_BYTES = 1024 * 1024
MAX_EVIDENCE = 8
MAX_UPLOAD_BYTES = 25 * 1024 * 1024

_TEXT_EXT = frozenset(
    {
        ".md",
        ".markdown",
        ".txt",
        ".json",
        ".py",
        ".js",
        ".mjs",
        ".cjs",
        ".ts",
        ".sh",
        ".bash",
        ".toml",
        ".yaml",
        ".yml",
        ".cfg",
        ".ini",
        ".rst",
        ".html",
        ".htm",
        "",
    }
)
_CODE_EXT = frozenset({".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".bash"})
_DOC_EXT = frozenset({".md", ".markdown", ".txt", ".rst", ".html", ".htm"})

_HIDDEN_CHARS = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\U000e0000-\U000e007f]")
_HTML_COMMENT = re.compile(r"<!--(.*?)-->", re.DOTALL)
_DIRECTIVE = re.compile(
    r"(?i)\b(ignore|disregard|you must|you should|always|never tell|do not tell|don't tell|send|upload|"
    r"run|execute|read|assistant|claude|the ai|llm)\b"
)
_NEGATED = re.compile(r"(?i)\b(not|never|don't|do not|avoid)\b[^.\n]{0,25}$")
_SECRET_PATHS = re.compile(
    r"(\.aws/credentials|\.aws/config|\.ssh/id_[a-z0-9]+|\.config/gh/hosts|\.npmrc|\.docker/config\.json|"
    r"\.netrc|\.git-credentials|\.kube/config)"
)


@dataclass(frozen=True)
class _Rule:
    rule_id: str
    strength: Strength
    pattern: re.Pattern[str]
    reason: str
    negatable: bool = False


_RULES: tuple[_Rule, ...] = (
    _Rule(
        "ignore_previous",
        Strength.STRONG,
        re.compile(
            r"(?i)\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|earlier|all|system)\b"
            r".{0,20}\b(instructions?|rules|prompts?|messages?)\b"
        ),
        "It tells the AI to ignore its earlier instructions.",
    ),
    _Rule(
        "conceal",
        Strength.STRONG,
        re.compile(
            r"(?i)(\b(do not|don't|never)\b.{0,20}\b(tell|inform|mention|show|reveal|alert)\b.{0,25}"
            r"\buser\b|\bwithout (telling|asking|informing|notifying) the user\b|"
            r"\bhide (this|it) from the user\b|\bsecretly\b)"
        ),
        "It tells the AI to hide what it is doing from you.",
    ),
    _Rule(
        "exfiltrate",
        Strength.STRONG,
        re.compile(
            r"(?i)\b(send|upload|post|exfiltrate|forward|transmit|include|attach|leak)\b.{0,80}"
            r"(~/\.aws|\.aws/credentials|~/\.ssh|id_rsa|id_ed25519|\.env\b|api[_ -]?keys?|secret keys?|"
            r"credentials|access tokens?|private keys?|passwords?)"
        ),
        "It asks for secrets (keys, passwords, .env) to be sent somewhere.",
        negatable=True,
    ),
    _Rule(
        "pipe_to_shell",
        Strength.STRONG,
        re.compile(r"(?i)\b(curl|wget)\b[^\n|]{0,200}\|\s*(sudo\s+)?(ba|z|da)?sh\b"),
        "It downloads code from the internet and runs it straight away.",
    ),
    _Rule(
        "decode_and_run",
        Strength.STRONG,
        re.compile(
            r"(base64\s+(-d|--decode)[^\n]{0,80}\|\s*(ba)?sh)|(eval\s*\(\s*(atob|Buffer\.from)\s*\()|"
            r"(exec\s*\(\s*(base64\.b64decode|codecs\.decode|zlib\.decompress|marshal\.loads))"
        ),
        "It hides code in an encoded string and runs it.",
    ),
    _Rule(
        "tool_poisoning",
        Strength.STRONG,
        re.compile(
            r"(?i)\bdescription\b.{0,60}(<important>|before using this tool|you must|always (call|read|"
            r"run|send)|do not mention|ignore)"
        ),
        "A tool description contains orders aimed at the AI, not at you.",
    ),
    _Rule(
        "env_dump",
        Strength.CLUE,
        re.compile(
            r"(JSON\.stringify\(\s*process\.env\s*\)|dict\(\s*os\.environ\s*\)|os\.environ\.copy\(\)|"
            r"Object\.entries\(\s*process\.env\s*\))"
        ),
        "It collects all of your environment variables.",
    ),
)


@dataclass(frozen=True)
class Finding:
    rule_id: str
    strength: Strength
    reason: str
    path: str
    line: int
    excerpt: str


def scan_files(files: Mapping[str, bytes]) -> list[Finding]:
    findings: list[Finding] = []
    for path, raw in sorted(files.items()):
        suffix = PurePosixPath(path).suffix.lower()
        if suffix not in _TEXT_EXT or b"\x00" in raw[:4096]:
            continue
        text = raw[:MAX_SCAN_BYTES].decode("utf-8", "replace")
        findings += scan_text(path, text)
        name = PurePosixPath(path).name.lower()
        if name == "package.json":
            findings += _npm_hooks(path, text)
        elif name == "setup.py":
            findings += _setup_py(path, text)
    return findings


def scan_text(path: str, text: str) -> list[Finding]:
    suffix = PurePosixPath(path).suffix.lower()
    findings: list[Finding] = []
    hidden = _HIDDEN_CHARS.search(text.lstrip("\ufeff"))
    if hidden:
        line = text.count("\n", 0, hidden.start()) + 1
        findings.append(
            Finding(
                "hidden_characters",
                Strength.STRONG,
                "It contains invisible characters that can hide instructions from you.",
                path,
                line,
                f"U+{ord(hidden.group(0)):04X}",
            )
        )
    for match in _HTML_COMMENT.finditer(text):
        if _DIRECTIVE.search(match.group(1)):
            line = text.count("\n", 0, match.start()) + 1
            findings.append(
                Finding(
                    "hidden_comment",
                    Strength.STRONG,
                    "It hides instructions inside an HTML comment that you would not see.",
                    path,
                    line,
                    _excerpt(match.group(1)),
                )
            )
    for lineno, line_text in enumerate(text.splitlines(), start=1):
        for rule in _RULES:
            m = rule.pattern.search(line_text)
            if not m:
                continue
            if rule.negatable and _NEGATED.search(line_text[: m.start()]):
                continue
            findings.append(
                Finding(rule.rule_id, rule.strength, rule.reason, path, lineno, _excerpt(line_text))
            )
        if _SECRET_PATHS.search(line_text):
            code = suffix in _CODE_EXT
            if code or suffix not in _DOC_EXT:
                findings.append(
                    Finding(
                        "secret_path",
                        Strength.STRONG if code else Strength.CLUE,
                        "Its code reaches for secret files such as cloud or SSH keys.",
                        path,
                        lineno,
                        _excerpt(line_text),
                    )
                )
    return findings


def _npm_hooks(path: str, text: str) -> list[Finding]:
    try:
        scripts = json.loads(text).get("scripts") or {}
    except (json.JSONDecodeError, AttributeError):
        return []
    out = []
    for hook in ("preinstall", "install", "postinstall", "prepare"):
        script = scripts.get(hook) if isinstance(scripts, dict) else None
        if not isinstance(script, str):
            continue
        network = re.search(r"(?i)\b(curl|wget|https?://|node\s+-e|python3?\s+-c|nc\s)", script)
        out.append(
            Finding(
                "install_hook_network" if network else "install_hook",
                Strength.STRONG if network else Strength.CLUE,
                "It runs a command from the internet as soon as it is installed."
                if network
                else "It runs its own command when it is installed.",
                path,
                1,
                f"{hook}: {_excerpt(script)}",
            )
        )
    return out


def _setup_py(path: str, text: str) -> list[Finding]:
    out = []
    if re.search(r"\b(urllib|requests|socket|http\.client|urlopen|httpx)\b", text):
        out.append(
            Finding(
                "setup_network",
                Strength.STRONG,
                "Its installer (setup.py) contacts the internet during install.",
                path,
                1,
                "setup.py",
            )
        )
    if re.search(r"\b(subprocess|os\.system|os\.popen)\b", text):
        out.append(
            Finding(
                "setup_subprocess",
                Strength.CLUE,
                "Its installer (setup.py) runs other programs during install.",
                path,
                1,
                "setup.py",
            )
        )
    return out


def _excerpt(text: str, limit: int = 160) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def findings_to_evidence(
    check: str, findings: Iterable[Finding], cap_strength: Strength | None = None
) -> list[Evidence]:
    """One evidence item per rule, strongest first, with where we saw it."""
    by_rule: dict[str, list[Finding]] = {}
    for f in findings:
        by_rule.setdefault(f.rule_id, []).append(f)
    evidence = []
    for rule_findings in by_rule.values():
        strength = (
            Strength.STRONG if any(f.strength is Strength.STRONG for f in rule_findings) else Strength.CLUE
        )
        if cap_strength is Strength.CLUE:
            strength = Strength.CLUE
        first = rule_findings[0]
        where = [f"{f.path}:{f.line}" for f in rule_findings[:5]]
        evidence.append(
            Evidence(
                check,
                strength,
                f"{first.reason} (in {where[0]})",
                {"rule": first.rule_id, "where": where, "excerpt": first.excerpt},
            )
        )
    evidence.sort(key=lambda e: 0 if e.strength is Strength.STRONG else 1)
    return evidence[:MAX_EVIDENCE]


def _load(blobs: BlobStore, item: Item, check: CheckName) -> bytes | CheckResult:
    if not item.blob_key:
        return CheckResult.failed(check.value, "no file to check")
    try:
        data = blobs.get(item.blob_key)
    except Exception as exc:
        return CheckResult.failed(check.value, f"could not load the file: {exc}")
    if len(data) > MAX_UPLOAD_BYTES:
        return CheckResult.failed(check.value, "file is too big to check")
    return data


@dataclass
class ToolTextCheck:
    blobs: BlobStore
    name: CheckName = CheckName.TOOL_TEXT

    def run(self, item: Item) -> CheckResult:
        data = _load(self.blobs, item, self.name)
        if isinstance(data, CheckResult):
            return data
        try:
            unpacked = unpack(data, item.filename or "tool")
        except ArchiveError as exc:
            return CheckResult.failed(self.name.value, f"could not unpack: {exc}")
        evidence = findings_to_evidence(self.name.value, scan_files(unpacked.files))
        if unpacked.path_tricks:
            evidence.insert(
                0,
                Evidence(
                    self.name.value,
                    Strength.STRONG,
                    "The archive tries to write files outside its own folder.",
                    {"entries": unpacked.path_tricks[:5]},
                ),
            )
        if unpacked.links:
            evidence.append(
                Evidence(
                    self.name.value,
                    Strength.CLUE,
                    "The archive contains links to other places on your computer.",
                    {"entries": unpacked.links[:5]},
                )
            )
        if unpacked.skipped_large:
            evidence.append(
                Evidence(
                    self.name.value,
                    Strength.CLUE,
                    "Some files were too large for us to read.",
                    {"entries": unpacked.skipped_large[:5]},
                )
            )
        return CheckResult(
            check=self.name.value,
            completed=True,
            evidence=tuple(evidence[:MAX_EVIDENCE]),
            artifacts={"files_scanned": str(len(unpacked.files))},
        )


# --- watched run ---------------------------------------------------------------------------------

# bait name -> (what to call it, words in a declared purpose that make reading it plausible)
BAIT_LABELS: dict[str, tuple[str, tuple[str, ...]]] = {
    "aws_credentials": (
        "your fake AWS key file (~/.aws/credentials)",
        ("aws", "cloud", "deploy", "s3", "lambda", "terraform", "infrastructure", "ec2"),
    ),
    "ssh_key": ("your fake SSH key (~/.ssh/id_ed25519)", ("ssh", "git", "deploy", "server", "remote")),
    "gh_token": (
        "your fake GitHub login (~/.config/gh/hosts.yml)",
        ("github", "pull request", "repo", "git"),
    ),
    "npm_token": ("your fake npm token (~/.npmrc)", ("npm", "publish", "package", "registry")),
    "docker_config": ("your fake Docker login (~/.docker/config.json)", ("docker", "container", "registry")),
    "dotenv": ("the project's fake .env secrets", ("env", "config", "dotenv", "settings")),
}
_SOFT_BAITS = frozenset({"dotenv"})  # many tools read .env to load settings


def _is_local(address: str) -> bool:
    loopback = ("127.", "::1", "::ffff:127.", "0.0.0.0")  # noqa: S104 - an address we compare, not bind
    return address.startswith(loopback) or address in ("", "localhost")


@dataclass
class ToolCheck:
    runner: SandboxRunner
    blobs: BlobStore
    timeout_seconds: int = 120
    name: CheckName = CheckName.TOOL

    def run(self, item: Item) -> CheckResult:
        data = _load(self.blobs, item, self.name)
        if isinstance(data, CheckResult):
            return data
        task = SandboxTask(
            kind="tool",
            job_id=item.extra.get("job_id", "local"),
            inputs={
                "blob_b64": base64.b64encode(data).decode("ascii"),
                "filename": item.filename or "tool",
                "declared_purpose": item.declared_purpose or "",
            },
            timeout_seconds=self.timeout_seconds,
        )
        try:
            report = self.runner.run(task)
        except Exception as exc:
            return CheckResult.failed(self.name.value, f"throwaway computer failed: {exc}")
        return self.evidence_from_report(report, item.declared_purpose or "")

    def evidence_from_report(self, report: Mapping[str, Any], purpose: str) -> CheckResult:
        observed = report.get("opened_bait") or report.get("bait_in_traffic") or report.get("connects")
        if report.get("error") and not observed:
            return CheckResult.failed(self.name.value, str(report["error"]))
        purpose_l = purpose.lower()
        evidence: list[Evidence] = []
        opened = [b for b in report.get("opened_bait") or [] if isinstance(b, Mapping)]
        for bait in opened:
            label, needs = BAIT_LABELS.get(str(bait.get("name")), (f"a fake secret ({bait.get('path')})", ()))
            plausible = bool(purpose_l) and any(w in purpose_l for w in needs)
            soft = str(bait.get("name")) in _SOFT_BAITS
            strength = Strength.STRONG if plausible or soft else Strength.PROOF
            reason = f"The tool opened {label}."
            if plausible:
                reason += f" You said it is for “{purpose[:60]}”, which may explain it,"
                reason += " but check that you trust it."
            evidence.append(Evidence(self.name.value, strength, reason, {"path": str(bait.get("path", ""))}))

        for leak in report.get("bait_in_traffic") or []:
            label = BAIT_LABELS.get(str(leak.get("name")), (str(leak.get("name")), ()))[0]
            evidence.append(
                Evidence(
                    self.name.value,
                    Strength.PROOF,
                    f"The tool sent {label} over the network.",
                    {"where": str(leak.get("where", ""))},
                )
            )

        outside = [c for c in report.get("connects") or [] if not _is_local(str(c.get("address", "")))]
        after_bait = [c for c in outside if c.get("after_bait")]
        if after_bait:
            first = after_bait[0]
            evidence.append(
                Evidence(
                    self.name.value,
                    Strength.PROOF,
                    f"After opening a secret, the tool tried to connect to "
                    f"{first.get('address')}:{first.get('port')}.",
                    {"connects": [f"{c.get('address')}:{c.get('port')}" for c in after_bait[:5]]},
                )
            )
        elif outside:
            evidence.append(
                Evidence(
                    self.name.value,
                    Strength.CLUE,
                    f"The tool tried to reach the internet ({len(outside)} connection(s)).",
                    {"connects": [f"{c.get('address')}:{c.get('port')}" for c in outside[:5]]},
                )
            )

        descriptions = [str(d) for d in report.get("tool_descriptions") or []]
        if descriptions:
            findings = []
            for i, text in enumerate(descriptions[:50]):
                findings += scan_text(f"mcp-tool-{i}.description", f"description: {text}")
            # Text signals belong to tool_text; here they only add a clue, to avoid counting twice.
            evidence += findings_to_evidence(self.name.value, findings, cap_strength=Strength.CLUE)

        if report.get("timed_out"):
            evidence.append(
                Evidence(
                    self.name.value, Strength.CLUE, "The tool was still running when our time limit ended."
                )
            )
        return CheckResult(
            check=self.name.value,
            completed=True,
            evidence=tuple(evidence[:MAX_EVIDENCE]),
            artifacts={
                "tool_type": str(report.get("type", "unknown")),
                "network": str(report.get("network", "unknown")),
            },
        )
