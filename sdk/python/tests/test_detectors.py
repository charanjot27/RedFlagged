import pytest

from redflagged_shield.detectors import luhn_valid, redact, scan_request, scan_text, verhoeff_valid
from tests.conftest import AWS_KEY, GITHUB_TOKEN, VECTORS


@pytest.mark.parametrize("vector", VECTORS, ids=[v["text"][:40] for v in VECTORS])
def test_shared_vectors(vector):
    assert sorted({f.kind for f in scan_text(vector["text"])}) == sorted(vector["kinds"])


def test_checksums():
    assert verhoeff_valid("234123412346") and not verhoeff_valid("234123412345")
    assert luhn_valid("4111111111111111") and not luhn_valid("4111111111111112")


def test_previews_never_show_the_whole_value():
    for vector in VECTORS:
        for finding in scan_text(vector["text"]):
            assert len(finding.preview) <= 7
    assert redact("short") == "…"
    assert redact(AWS_KEY) == "AKIA…EF"


def test_secret_to_its_own_service_is_normal():
    sigv4 = [("Authorization", f"AWS4-HMAC-SHA256 Credential={AWS_KEY}/20261219/ap-south-1/s3/aws4_request")]
    assert scan_request("s3.ap-south-1.amazonaws.com", "https://s3.ap-south-1.amazonaws.com/b", sigv4) == []
    assert [f.kind for f in scan_request("evil.example", "https://evil.example/", sigv4)] == [
        "aws_access_key_id"
    ]
    gh = [("Authorization", f"token {GITHUB_TOKEN}")]
    assert scan_request("api.github.com", "https://api.github.com/user", gh) == []
    assert scan_request("api.github.com.evil.example", "https://x/", gh)  # suffix tricks don't count


def test_session_tokens_in_auth_headers_are_normal_but_not_in_bodies():
    jwt = "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
    assert scan_request("api.example", "https://api.example/", [("Authorization", f"Bearer {jwt}")]) == []
    assert [f.kind for f in scan_request("api.example", "https://api.example/", [], jwt)] == ["jwt"]


def test_where_is_reported_and_encoding_is_undone():
    found = scan_request(
        "x.example", "https://x.example/p?otp=482913", [("X-Card", "4111111111111111")], b"password=a%40b123"
    )
    assert {(f.kind, f.where) for f in found} == {
        ("otp_field", "url"),
        ("card_number", "header"),
        ("password_field", "body"),
    }
    assert all(f.host == "x.example" for f in found)


def test_ordinary_data_is_quiet():
    ordinary = (
        '{"order_id": "ORD-2026-000123", "ts": 1734567890123, "amount": 49999, "qty": 3, '
        '"uuid": "550e8400-e29b-41d4-a716-446655440000", "date": "2026-12-19", "version": "1.2.3", '
        '"pinned": true, "sku": "SKU-883920", "phone_hash": "a1b2c3"}'
    )
    assert (
        scan_request(
            "api.example", "https://api.example/orders?page=2&limit=50", [("X-Request-Id", "8d7f")], ordinary
        )
        == []
    )


def test_large_bodies_are_cut_at_one_megabyte():
    body = b"a" * 2_000_000 + b" password=hunter2"
    assert scan_request("x.example", "https://x.example/", [], body) == []
