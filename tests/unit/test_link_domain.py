from redflagged.application.checks.link_domain import LinkDomainCheck
from redflagged.domain.evidence import Strength
from redflagged.domain.items import CheckName, Item, ItemKind
from redflagged.domain.sites import GenuineSites

SITES = GenuineSites.default()


class FakeAge:
    def __init__(self, days=None, crash=False):
        self.days, self.crash, self.asked = days, crash, []

    def age_days(self, domain):
        self.asked.append(domain)
        if self.crash:
            raise RuntimeError("rdap down")
        return self.days


def run(url, age=None):
    return LinkDomainCheck(SITES, age).run(Item(kind=ItemKind.LINK, url=url))


def strengths(result):
    return [e.strength for e in result.evidence]


def test_genuine_site_gives_no_evidence_and_no_age_lookup():
    age = FakeAge(days=1)
    result = run("https://retail.onlinesbi.sbi/login", age)
    assert result.check == CheckName.LINK_DOMAIN.value
    assert result.completed and result.evidence == ()
    assert age.asked == []


def test_lookalike_is_strong():
    result = run("https://sbi-kyc-update.com/verify")
    assert strengths(result) == [Strength.STRONG]
    assert "sbi.co.in" in result.evidence[0].reason


def test_userinfo_trick_is_strong():
    result = run("https://www.sbi.co.in@evil.example/login")
    assert Strength.STRONG in strengths(result)
    assert "evil.example" in result.evidence[0].reason


def test_private_ip_is_a_clue_and_completes():
    result = run("http://192.168.0.1/admin")
    assert result.completed and strengths(result) == [Strength.CLUE]
    assert "private network" in result.evidence[0].reason


def test_public_ip_is_a_clue():
    result = run("http://203.0.113.9/kyc")
    assert strengths(result) == [Strength.CLUE]


def test_young_domain_is_a_clue():
    result = run("https://best-offers-today.shop/", FakeAge(days=12))
    assert strengths(result) == [Strength.CLUE]
    assert "12 days" in result.evidence[0].reason


def test_old_unknown_domain_gives_nothing():
    assert run("https://some-old-blog.org/post", FakeAge(days=4000)).evidence == ()


def test_age_lookup_failure_does_not_fail_the_check():
    result = run("https://some-old-blog.org/post", FakeAge(crash=True))
    assert result.completed and result.evidence == ()


def test_punycode_without_brand_is_a_clue():
    result = run("https://" + "मसाला.com".encode("idna").decode())
    assert strengths(result) == [Strength.CLUE]


def test_missing_link_fails():
    result = LinkDomainCheck(SITES).run(Item(kind=ItemKind.LINK))
    assert not result.completed
