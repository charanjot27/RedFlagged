import pytest

from redflagged.domain.sites import GenuineSites, edit_distance, registrable_domain, skeleton


@pytest.fixture(scope="module")
def sites():
    return GenuineSites.default()


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("login.sbi.co.in", "sbi.co.in"),
        ("www.incometax.gov.in", "incometax.gov.in"),
        ("a.b.example.com", "example.com"),
        ("Example.COM.", "example.com"),
        ("shop.example.co.uk", "example.co.uk"),
        ("scam.github.io", "scam.github.io"),
        ("192.168.1.10", "192.168.1.10"),
        ("bank.com@evil.example", "evil.example"),
    ],
)
def test_registrable_domain(host, expected):
    assert registrable_domain(host) == expected


def test_genuine_is_exact_never_substring(sites):
    assert sites.is_genuine("www.onlinesbi.sbi")
    assert sites.is_genuine("retail.sbi.co.in")
    assert not sites.is_genuine("sbi.co.in.kyc-update.xyz")
    assert not sites.is_genuine("mysbi.co.in")
    assert not sites.is_genuine("hdfcbank.com.verify.top")


@pytest.mark.parametrize(
    ("host", "imitates"),
    [
        ("sbi-kyc-update.com", "sbi.co.in"),
        ("sbi.co.in.kyc-update.xyz", "sbi.co.in"),
        ("hdfcbank.secure-login.xyz", "hdfcbank.com"),
        ("paytrn.com", "paytm.com"),
        ("icicl.com", "icicibank.com"),
        ("amaz0n.in", "amazon.in"),
        ("facebok.com", "facebook.com"),
        ("incometax-refund.in", "incometax.gov.in"),
        ("xn--sb-login-uhh.com", "sbi.co.in"),  # "sbі-login.com" with a Cyrillic і
        ("bankofbaroda-kyc.com", "bankofbaroda.in"),
        ("xn--80ak6aa92e.com", "apple.com"),  # "аррӏе.com" written in Cyrillic
    ],
)
def test_lookalikes(sites, host, imitates):
    assert sites.lookalike_of(host) == imitates


@pytest.mark.parametrize(
    "host",
    ["sbi.co.in", "netbanking.hdfcbank.com", "example.com", "mytea-shop.in", "amazon.de", "github.io", ""],
)
def test_not_lookalikes(sites, host):
    assert sites.lookalike_of(host) is None


def test_brand_named_in_page(sites):
    assert sites.brand_named_in("State Bank of India: KYC update required") == "sbi.co.in"
    assert sites.brand_named_in("Complete your Paytm KYC now") == "paytm.com"
    assert sites.brand_named_in("Masala chai at home") is None
    assert sites.brand_named_in("subsidy for pnbs") is None  # whole words only


def test_from_lines_ignores_comments_and_keeps_brands():
    sites = GenuineSites.from_lines(["# comment", "", "Example.com example # trailing", "www.other.org"])
    assert sites.domains == {"example.com", "other.org"}
    assert sites.brands == {"example": "example.com"}


def test_helpers():
    assert skeleton("рaуtm") == "paytm"
    assert edit_distance("paytm", "paytn") == 1
    assert edit_distance("abcdef", "badcfe") == 3
    assert edit_distance("short", "a-much-longer-word", limit=2) == 3
