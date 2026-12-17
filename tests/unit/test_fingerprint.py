import pytest

from redflagged.domain.fingerprint import (
    clean_url,
    file_fingerprint,
    keyed_hash,
    link_fingerprint,
    number_fingerprint,
    text_fingerprint,
    tidy_text,
)

KEY = b"k" * 32


def test_clean_url_removes_only_tracking():
    assert (
        clean_url("HTTPS://Example.COM:443/a?utm_source=x&id=5&fbclid=y#frag") == "https://example.com/a?id=5"
    )


def test_clean_url_keeps_userinfo_tricks():
    assert "sbi.co.in@" in clean_url("https://sbi.co.in@evil.example/login")


def test_clean_url_idna():
    assert clean_url("https://exämple.com/").startswith("https://xn--")


def test_tidy_text_normalises_invisible_differences():
    assert tidy_text("Hello\u200b   WORLD") == tidy_text("hello world")


def test_keyed_hash_needs_a_real_key():
    with pytest.raises(ValueError):
        keyed_hash(b"short", "x")


def test_fingerprints_are_keyed_and_typed():
    assert link_fingerprint(KEY, "https://a.com/?utm_x=1") == link_fingerprint(KEY, "https://a.com/")
    assert link_fingerprint(KEY, "https://a.com") != link_fingerprint(b"j" * 32, "https://a.com")
    assert text_fingerprint(KEY, "Hi  there").startswith("text:")
    assert file_fingerprint(b"abc").startswith("file:")
    assert number_fingerprint(KEY, "+91 98765-43210") == number_fingerprint(KEY, "9876543210")
