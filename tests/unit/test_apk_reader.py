import contextlib
import io
import zipfile

import pytest

from redflagged.adapters.apk_reader import ApkError, ApkLimits, ApkReader, is_apk, parse_axml, read_apk
from tests.samples.apk_builder import build_apk, encode_axml, manifest

PERM_SMS = "android.permission.READ_SMS"
ACCESSIBILITY = "android.permission.BIND_ACCESSIBILITY_SERVICE"


def test_reads_manifest_without_running_anything():
    data = build_apk(
        manifest(
            "com.wedding.card",
            [PERM_SMS, "android.permission.INTERNET"],
            "Wedding Card",
            [("com.wedding.Helper", ACCESSIBILITY)],
            "com.wedding.SmsCatcher",
        )
    )
    info = read_apk(data)
    assert info.package == "com.wedding.card"
    assert info.label == "Wedding Card"
    assert PERM_SMS in info.permissions
    assert info.accessibility_services == ("com.wedding.Helper",)
    assert info.sms_receivers == ("com.wedding.SmsCatcher",)
    assert info.signed and not info.debug_signed
    assert "https://collect.example.invalid/sms" in info.urls


def test_debug_certificate_and_unsigned():
    assert read_apk(build_apk(manifest("a.b"), cert=b"...CN=Android Debug...")).debug_signed
    assert not read_apk(build_apk(manifest("a.b"), cert=None)).signed


def test_not_a_zip_or_no_manifest():
    with pytest.raises(ApkError):
        read_apk(b"%PDF-1.7 not an app")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("hello.txt", "hi")
    with pytest.raises(ApkError, match="not an Android app"):
        read_apk(buf.getvalue())
    assert not is_apk(buf.getvalue())


def test_zip_bomb_is_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("AndroidManifest.xml", encode_axml(manifest("a.b")))
        zf.writestr("assets/bomb.bin", b"\x00" * (20 * 1024 * 1024))
    with pytest.raises(ApkError, match="compression bomb"):
        read_apk(buf.getvalue())


def test_size_and_entry_limits():
    data = build_apk(manifest("a.b"))
    with pytest.raises(ApkError, match="larger"):
        read_apk(data, ApkLimits(max_file_bytes=100))
    with pytest.raises(ApkError, match="too many entries"):
        read_apk(data, ApkLimits(max_entries=1))


def test_path_trick_is_rejected():
    data = build_apk(manifest("a.b"), extra={"../../evil.sh": b"echo"})
    with pytest.raises(ApkError, match="path trick"):
        read_apk(data)


@pytest.mark.parametrize(
    "blob", [b"", b"\x03\x00\x08\x00", b"\x03\x00\x08\x00\xff\xff\x00\x00" + b"\x01" * 40]
)
def test_malformed_binary_xml_raises_apk_error(blob):
    with pytest.raises(ApkError):
        parse_axml(blob)


def test_truncated_manifest_never_crashes():
    good = encode_axml(manifest("com.x", [PERM_SMS], "Card"))
    for cut in range(0, len(good), 7):
        with contextlib.suppress(ApkError):
            parse_axml(good[:cut])


def test_reader_port():
    reader = ApkReader()
    data = build_apk(manifest("a.b"))
    assert reader.is_app(data)
    assert reader.read(data).package == "a.b"


def test_sandbox_taste_app_cli(tmp_path):
    import base64
    import json
    import subprocess
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[2] / "sandbox" / "taste_app.py"
    task = {
        "kind": "app",
        "job_id": "t",
        "timeout_seconds": 30,
        "inputs": {"blob_b64": base64.b64encode(build_apk(manifest("com.card", [PERM_SMS]))).decode()},
    }
    (tmp_path / "task.json").write_text(json.dumps(task))
    subprocess.run(
        [sys.executable, str(script), "--task", str(tmp_path / "task.json"), "--out", str(tmp_path / "o")],
        check=True,
        timeout=60,
    )
    report = json.loads((tmp_path / "o" / "report.json").read_text())
    assert report["error"] is None and report["app"]["package"] == "com.card"
