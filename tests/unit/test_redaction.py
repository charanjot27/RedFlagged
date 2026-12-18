import pytest

from redflagged.application.redaction import redact


@pytest.mark.parametrize(
    ("text", "gone", "kept"),
    [
        ("Your OTP is 482913", "482913", "Your OTP is"),
        ("call +91 98765 43210 now", "98765", "call"),
        ("call 9876543210 now", "9876543210", "now"),
        ("pay to rahul.k@okaxis", "rahul.k", "pay to"),
        ("mail me at a.b@example.com", "a.b@example.com", "mail me"),
        ("card 4111 1111 1111 1111 expiring", "4111", "expiring"),
        ("aadhaar 1234 5678 9012", "5678", "aadhaar"),
        ("open https://sbi-kyc.example/login", "sbi-kyc", "open"),
        ("account 123456789012", "123456789012", "account"),
    ],
)
def test_personal_details_are_removed(text, gone, kept):
    out = redact(text)
    assert gone not in out
    assert kept in out


def test_amounts_and_years_stay():
    out = redact("Pay Rs 5000 or ₹ 25000 before 2026")
    assert "5000" in out and "25000" in out and "2026" in out
