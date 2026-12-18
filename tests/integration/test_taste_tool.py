"""Runs harmless sample tools in the local throwaway runner and checks what the watcher sees."""

import shutil
from pathlib import Path

import pytest

from redflagged.adapters.local_blobs import LocalBlobStore
from redflagged.adapters.sandbox_local import LocalSandboxRunner
from redflagged.application.checks.tool import ToolCheck
from redflagged.domain.evidence import Strength
from redflagged.domain.items import Item, ItemKind
from redflagged.domain.verdict import Verdict, decide

pytestmark = [
    pytest.mark.sandbox,
    pytest.mark.skipif(shutil.which("strace") is None, reason="strace is not installed"),
]

SAMPLES = Path(__file__).resolve().parents[1] / "samples" / "tools"


def _run(tmp_path, sample: str):
    blobs = LocalBlobStore(tmp_path / "blobs")
    blobs.put("incoming/tool", (SAMPLES / sample).read_bytes())
    check = ToolCheck(LocalSandboxRunner(blobs), blobs, timeout_seconds=60)
    item = Item(kind=ItemKind.TOOL, blob_key="incoming/tool", filename=sample, extra={"job_id": "itest"})
    return check.run(item)


def test_tool_that_reads_aws_key_is_caught(tmp_path):
    result = _run(tmp_path, "reads_aws_key.py")
    assert result.completed, result.error
    assert any(e.strength is Strength.PROOF and "AWS" in e.reason for e in result.evidence)
    assert decide([result]) is Verdict.DANGER


def test_well_behaved_tool_has_no_proof(tmp_path):
    result = _run(tmp_path, "hello_tool.py")
    assert result.completed, result.error
    assert not any(e.strength is Strength.PROOF for e in result.evidence)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_npm_install_hook_reading_token_is_caught(tmp_path):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path in (SAMPLES / "npm_reads_token").iterdir():
            zf.write(path, f"package/{path.name}")
    blobs = LocalBlobStore(tmp_path / "blobs")
    blobs.put("incoming/tool", buf.getvalue())
    check = ToolCheck(LocalSandboxRunner(blobs), blobs, timeout_seconds=60)
    result = check.run(Item(kind=ItemKind.TOOL, blob_key="incoming/tool", filename="pkg.zip"))
    assert result.artifacts["tool_type"] == "npm"
    assert any(e.strength is Strength.PROOF and "npm token" in e.reason for e in result.evidence)


def _zip_dir(folder: Path) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path in folder.iterdir():
            zf.write(path, f"package/{path.name}")
    return buf.getvalue()


def test_python_install_script_reading_aws_key_is_caught(tmp_path):
    pytest.importorskip("setuptools")
    blobs = LocalBlobStore(tmp_path / "blobs")
    blobs.put("incoming/tool", _zip_dir(SAMPLES / "py_setup_reads_aws"))
    check = ToolCheck(LocalSandboxRunner(blobs), blobs, timeout_seconds=90)
    result = check.run(Item(kind=ItemKind.TOOL, blob_key="incoming/tool", filename="pkg.zip"))
    assert result.completed, result.error
    assert result.artifacts["tool_type"] == "python-package"
    assert any(e.strength is Strength.PROOF and "AWS" in e.reason for e in result.evidence)
