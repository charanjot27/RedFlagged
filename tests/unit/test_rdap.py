from datetime import UTC, datetime

from redflagged.adapters.rdap import RdapDomainAge, age_from_rdap

NOW = datetime(2026, 12, 17, tzinfo=UTC)


def test_age_from_registration_event():
    data = {
        "events": [
            {"eventAction": "last changed", "eventDate": "2026-12-01T00:00:00Z"},
            {"eventAction": "registration", "eventDate": "2026-12-07T10:00:00Z"},
        ]
    }
    assert age_from_rdap(data, NOW) == 9


def test_unknown_shapes_give_none():
    assert age_from_rdap({"events": []}, NOW) is None
    assert age_from_rdap({"events": [{"eventAction": "registration", "eventDate": "soon"}]}, NOW) is None
    assert age_from_rdap(["not", "a", "dict"], NOW) is None


def test_ip_and_bare_names_are_not_looked_up():
    rdap = RdapDomainAge(base_url="http://127.0.0.1:9/{domain}")
    assert rdap.age_days("192.168.1.1") is None
    assert rdap.age_days("localhost") is None


def test_lookup_failure_gives_none():
    assert RdapDomainAge(timeout=0.5, base_url="http://127.0.0.1:9/{domain}").age_days("example.com") is None
