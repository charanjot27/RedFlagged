"""scripts/deploy.sh in --dry-run against fake aws/sam/docker: every step runs, keys never leak."""

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "deploy.sh"
TOKEN = "123456:SECRET-TELEGRAM-TOKEN-xyz"
GOOGLE = "AIzaSECRET-GOOGLE-KEY-abc"

FAKE_AWS = """#!/usr/bin/env bash
echo "aws $*" >> "$FAKE_LOG"
case "$*" in
  "sts get-caller-identity"*) echo 123456789012 ;;
  "secretsmanager describe-secret"*|"cloudformation describe-stacks"*) exit 255 ;;
  "ecr describe-repositories"*) exit 255 ;;
  *) cat >/dev/null 2>&1 || true ;;
esac
"""
FAKE_OTHER = """#!/usr/bin/env bash
echo "$(basename "$0") $*" >> "$FAKE_LOG"
"""

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _tool(folder: Path, name: str, body: str) -> None:
    path = folder / name
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def run_dry(tmp_path, *args, stdin=""):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    _tool(bin_dir, "aws", FAKE_AWS)
    for name in ("sam", "docker", "curl"):
        _tool(bin_dir, name, FAKE_OTHER)
    log = tmp_path / "calls.log"
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "FAKE_LOG": str(log),
        "RF_STATE_DIR": str(tmp_path / "state"),
    }
    proc = subprocess.run(
        ["bash", str(SCRIPT), "--dry-run", *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    return proc, (log.read_text() if log.exists() else "")


def test_dry_run_walks_every_step_without_changing_anything(tmp_path):
    proc, calls = run_dry(tmp_path, "--yes", "--email", "ops@example.com", stdin=f"{TOKEN}\n{GOOGLE}\n")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out
    for expected in (
        "Logged in to AWS account 123456789012",
        "[dry-run] store secret redflagged/staging/telegram",
        "[dry-run] store secret redflagged/staging/factcheck",
        "docker buildx build --platform linux/amd64",
        "[dry-run] aws cloudformation deploy --stack-name redflagged-staging-network",
        "[dry-run] sam build",
        "[dry-run] sam deploy",
        "[dry-run] set Telegram webhook",
    ):
        assert expected in out, expected
    # Only read-only AWS calls really ran; sam/docker never ran.
    for line in calls.splitlines():
        assert line.startswith(
            ("aws sts", "aws secretsmanager describe", "aws cloudformation describe", "aws ecr describe")
        ), line
    # The keys never show up anywhere.
    config = (tmp_path / "state" / "samconfig-staging.toml").read_text()
    for secret in (TOKEN, GOOGLE):
        assert secret not in out and secret not in calls and secret not in config
    assert "AlarmEmail=ops@example.com" in config and "Stage=staging" in config


def test_not_logged_in_is_explained(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _tool(bin_dir, "aws", "#!/usr/bin/env bash\nexit 255\n")
    for name in ("sam", "docker", "curl"):
        _tool(bin_dir, name, "#!/usr/bin/env bash\n")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "RF_STATE_DIR": str(tmp_path / "s")}
    proc = subprocess.run(
        ["bash", str(SCRIPT), "--dry-run"], capture_output=True, text=True, env=env, timeout=60, check=False
    )
    assert proc.returncode == 1
    assert "aws sso login" in proc.stderr


def test_teardown_needs_the_stack_name_typed(tmp_path):
    proc, _ = run_dry(tmp_path, "--teardown", stdin="wrong-name\n")
    assert proc.returncode == 1 and "Nothing was deleted" in proc.stderr
    proc, _ = run_dry(tmp_path, "--teardown", stdin="redflagged-staging\n")
    assert proc.returncode == 0 and "[dry-run] sam delete" in proc.stdout
