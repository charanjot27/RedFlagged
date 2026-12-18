"""Find secrets in a project, and make format-preserving fakes for them."""

from __future__ import annotations

import json
import math
import os
import re
import secrets
import shutil
import string
import subprocess
import tempfile
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

MAX_SCAN_BYTES = 5 * 1024 * 1024
SKIP_DIRS = frozenset({".git", ".hg", ".svn"})
_ENV_LIKE = re.compile(
    r"(^|/)(\.env(\..*)?|.*\.env|.*\.ini|.*\.cfg|.*\.conf|.*\.properties|.*\.ya?ml|"
    r".*\.toml|.*\.json|.*\.tfvars|\.npmrc|\.pypirc|credentials)$",
    re.IGNORECASE,
)
_PLACEHOLDER = re.compile(
    r"(?i)(changeme|change_me|example|placeholder|your[_-]|xxxx|<[^>]+>|\$\{|\{\{|dummy|"
    r"redacted|\*\*\*)"
)


@dataclass(frozen=True)
class Rule:
    rule_id: str
    pattern: re.Pattern[str]
    description: str
    env_only: bool = False


RULES: tuple[Rule, ...] = (
    Rule(
        "private_key",
        re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----[\s\S]+?-----END (?:[A-Z]+ )*PRIVATE KEY-----"),
        "private key",
    ),
    Rule("aws_access_key", re.compile(r"\b((?:AKIA|ASIA)[A-Z2-7]{16})\b"), "AWS access key id"),
    Rule(
        "aws_secret_key",
        re.compile(r"(?i)aws_?secret_?access_?key\s*[:=]\s*['\"]?([A-Za-z0-9/+=]{40})\b"),
        "AWS secret access key",
    ),
    Rule(
        "github_token",
        re.compile(r"\b((?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,255}|github_pat_[A-Za-z0-9_]{60,255})\b"),
        "GitHub token",
    ),
    Rule("slack_token", re.compile(r"\b(xox[abprs]-[A-Za-z0-9-]{10,100})\b"), "Slack token"),
    Rule("stripe_key", re.compile(r"\b((?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,99})\b"), "Stripe secret key"),
    Rule("anthropic_key", re.compile(r"\b(sk-ant-[A-Za-z0-9_-]{20,200})"), "Anthropic API key"),
    Rule(
        "openai_key",
        re.compile(r"\b(sk-(?!ant-)(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{20,200})"),
        "OpenAI-style API key",
    ),
    Rule("google_api_key", re.compile(r"\b(AIza[0-9A-Za-z_-]{35})"), "Google API key"),
    Rule(
        "jwt",
        re.compile(r"\b(eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})"),
        "JSON web token",
    ),
    Rule(
        "generic_secret",
        re.compile(
            r"(?im)^\s*(?:export\s+)?[\"']?[A-Za-z0-9_.-]*(?:secret|token|password|passwd|pwd|api_?key|"
            r"apikey|private_?key|access_?key|auth)[A-Za-z0-9_.-]*[\"']?\s*[=:]\s*[\"']?([^\s'\"#,]{8,})"
        ),
        "secret value in a settings file",
        env_only=True,
    ),
)


@dataclass(frozen=True)
class Finding:
    path: str  # relative, POSIX
    line: int
    rule_id: str
    secret: str
    source: str = "builtin"

    def public(self) -> dict[str, object]:
        """Safe to print: never includes the secret itself."""
        return {
            "path": self.path,
            "line": self.line,
            "rule": self.rule_id,
            "source": self.source,
            "preview": redact(self.secret),
        }


def redact(secret: str) -> str:
    return secret[:4] + "…" + f"({len(secret)} chars)" if len(secret) > 8 else "…"


def entropy(value: str) -> float:
    counts = Counter(value)
    return -sum(c / len(value) * math.log2(c / len(value)) for c in counts.values())


def iter_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if not path.is_symlink() and path.is_file():
                yield path


def read_text(path: Path) -> str | None:
    """Text content, or None for binary or very large files."""
    try:
        if path.stat().st_size > MAX_SCAN_BYTES:
            return None
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:8192]:
        return None
    return raw.decode("utf-8", "surrogateescape")


def scan_text(rel: str, text: str) -> list[Finding]:
    env_like = bool(_ENV_LIKE.search(rel))
    found: list[Finding] = []
    taken: list[tuple[int, int]] = []
    for rule in RULES:
        if rule.env_only and not env_like:
            continue
        for m in rule.pattern.finditer(text):
            group = 1 if m.groups() else 0
            start, end = m.span(group)
            value = m.group(group)
            if any(s < end and start < e for s, e in taken):
                continue
            if rule.rule_id == "generic_secret" and (_PLACEHOLDER.search(value) or entropy(value) < 3.0):
                continue
            taken.append((start, end))
            found.append(Finding(rel, text.count("\n", 0, start) + 1, rule.rule_id, value))
    return found


def scan_path(root: Path) -> list[Finding]:
    root = root.resolve()
    findings: list[Finding] = []
    for path in iter_files(root):
        text = read_text(path)
        if text is not None:
            findings += scan_text(path.relative_to(root).as_posix(), text)
    findings += gitleaks(root)
    unique: dict[tuple[str, str], Finding] = {}
    for f in findings:
        unique.setdefault((f.path, f.secret), f)
    return sorted(unique.values(), key=lambda f: (f.path, f.line))


def gitleaks(root: Path) -> list[Finding]:
    """Merge gitleaks results when it is installed. Its absence is not an error."""
    exe = shutil.which("gitleaks")
    if not exe:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.json"
        proc = subprocess.run(
            [
                exe,
                "detect",
                "--no-git",
                "--source",
                str(root),
                "--report-format",
                "json",
                "--report-path",
                str(report),
                "--exit-code",
                "0",
                "--no-banner",
            ],
            capture_output=True,
            check=False,
            timeout=300,
        )
        if proc.returncode != 0 or not report.exists():
            return []
        try:
            items = json.loads(report.read_text() or "[]")
        except json.JSONDecodeError:
            return []
    out = []
    for item in items:
        file = Path(str(item.get("File", "")))
        try:
            rel = (file if file.is_absolute() else root / file).resolve().relative_to(root).as_posix()
        except ValueError:
            continue
        if item.get("Secret"):
            out.append(
                Finding(
                    rel,
                    int(item.get("StartLine") or 0),
                    str(item.get("RuleID", "gitleaks")),
                    str(item["Secret"]),
                    source="gitleaks",
                )
            )
    return out


_KEEP_PREFIXES = (
    "sk-ant-api03-",
    "sk-ant-",
    "sk-proj-",
    "sk-svcacct-",
    "sk-admin-",
    "sk_live_",
    "sk_test_",
    "rk_live_",
    "rk_test_",
    "github_pat_",
    "ghp_",
    "gho_",
    "ghu_",
    "ghs_",
    "ghr_",
    "xoxb-",
    "xoxp-",
    "xoxa-",
    "xoxr-",
    "xoxs-",
    "AKIA",
    "ASIA",
    "AIza",
    "eyJ",
    "sk-",
)


def make_fake(secret: str, taken: set[str]) -> str:
    """Same length, same kind of character in each place, same well-known prefix: tools still accept it."""
    if secret.startswith("-----BEGIN"):
        lines = secret.splitlines(keepends=True)
        head, body, tail = lines[0], "".join(lines[1:-1]), lines[-1]
        return head + _shuffle_chars(body) + tail
    prefix = next((p for p in _KEEP_PREFIXES if secret.startswith(p)), "")
    for _ in range(100):
        fake = prefix + _shuffle_chars(secret[len(prefix) :])
        if fake != secret and fake not in taken:
            return fake
    raise RuntimeError("could not make a unique fake")


def _shuffle_chars(text: str) -> str:
    out = []
    for ch in text:
        if ch in string.ascii_uppercase:
            out.append(secrets.choice(string.ascii_uppercase))
        elif ch in string.ascii_lowercase:
            out.append(secrets.choice(string.ascii_lowercase))
        elif ch in string.digits:
            out.append(secrets.choice(string.digits))
        else:
            out.append(ch)
    return "".join(out)
