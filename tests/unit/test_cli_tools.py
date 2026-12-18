"""The test-and-data tools: evaluate, prepare-data, index-photos, and the load test script."""

import csv
import io
import json

from PIL import Image
from scripts import load_test

from redflagged.entrypoints.cli import main


def _write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_evaluate_reports_and_applies_limits(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("LOCAL_STORE", "memory")
    samples = tmp_path / "s.csv"
    _write_csv(
        samples,
        [
            {
                "what": "text",
                "value": "Share the OTP you received now or your account is blocked",
                "label": "bad",
            },
            {"what": "text", "value": "See you at lunch tomorrow", "label": "genuine"},
        ],
    )
    args = ["--data-dir", str(tmp_path / "d"), "evaluate", str(samples), "--json"]
    assert main(args) == 0
    rows = {r["group"]: r for r in json.loads(capsys.readouterr().out)}
    assert rows["ALL"]["bad"] == 1 and rows["ALL"]["genuine"] == 1
    assert rows["ALL"]["hard_miss"] == 0 and rows["ALL"]["hard_false_alarm"] == 0
    # a scam answered "Not sure" is a soft miss: never counted as caught
    assert rows["text/en"]["soft_miss"] == 1


def test_evaluate_counts_unreadable_samples_as_failures(tmp_path, capsys):
    samples = tmp_path / "s.csv"
    _write_csv(samples, [{"what": "file", "value": "missing.apk", "label": "bad"}])
    assert main(["--data-dir", str(tmp_path / "d"), "evaluate", str(samples)]) == 1
    assert "could not be checked" in capsys.readouterr().err


def test_prepare_data_redacts_and_dedupes(tmp_path, capsys):
    source, out = tmp_path / "in.csv", tmp_path / "out.csv"
    _write_csv(
        source,
        [
            {"text": "OTP 482913 batao, call 9876543210", "label": "bank_kyc"},
            {"text": "OTP 111111 batao, call 9123456789", "label": "bank_kyc"},  # same after redaction
            {"text": "Kal milte hain", "label": "normal"},
        ],
    )
    assert main(["prepare-data", str(source), str(out)]) == 0
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert len(rows) == 2
    assert "482913" not in rows[0]["text"] and "9876543210" not in rows[0]["text"]
    assert rows[0]["label"] == "bank_kyc"


def test_index_photos_from_manifest(tmp_path, capsys):
    image = tmp_path / "flood.jpg"
    Image.new("RGB", (64, 64), (30, 90, 160)).save(image)
    manifest = tmp_path / "photos.csv"
    _write_csv(
        manifest,
        [
            {
                "file": "flood.jpg",
                "date": "2019-08-01",
                "place": "Kerala",
                "source": "https://example.org/fc",
            },
            {"file": "flood.jpg", "date": "", "place": "Kerala", "source": "https://example.org/fc"},
        ],
    )
    code = main(["--data-dir", str(tmp_path / "d"), "index-photos", str(manifest)])
    assert code == 1  # the second row has no date
    out = capsys.readouterr()
    assert "Added 1 photos (1 failed)" in out.out
    assert "missing date" in out.err


def test_load_test_refuses_plain_http_and_missing_secret(monkeypatch):
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    assert load_test.main(["--url", "https://x.example/telegram/webhook", "--chat-id", "1"]) == 2
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "s")
    assert load_test.main(["--url", "http://x.example/telegram/webhook", "--chat-id", "1"]) == 2


def test_load_test_sends_signed_updates(monkeypatch):
    seen = []

    class Response(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout):
        seen.append((request.get_header("X-telegram-bot-api-secret-token"), json.loads(request.data)))
        return Response()

    monkeypatch.setattr(load_test.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "s3cret")
    code = load_test.main(
        ["--url", "https://x.example/telegram/webhook", "--chat-id", "42", "-n", "5", "-c", "2"]
    )
    assert code == 0
    assert len(seen) == 5 and all(secret == "s3cret" for secret, _ in seen)
    assert len({u["update_id"] for _, u in seen}) == 5
    assert all(u["message"]["chat"]["id"] == 42 for _, u in seen)
