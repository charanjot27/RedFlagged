import socket

import pytest

from redflagged.adapters.netguard import BlockedAddress, check_url, is_public_ip


def resolver_for(*ips):
    def resolve(host, *_args, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in ips]

    return resolve


def failing_resolver(host, *_args, **_kwargs):
    raise socket.gaierror("no such host")


@pytest.mark.parametrize(
    ("ip", "public"),
    [
        ("8.8.8.8", True),
        ("2606:4700:4700::1111", True),
        ("10.1.2.3", False),
        ("172.16.0.1", False),
        ("192.168.1.1", False),
        ("127.0.0.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),
        ("::1", False),
        ("::ffff:127.0.0.1", False),
        ("::ffff:10.0.0.1", False),
        ("fe80::1", False),
        ("fc00::1", False),
        ("2002:7f00:1::", False),  # 6to4 wrapping 127.0.0.1
        ("224.0.0.1", False),
        ("not-an-ip", False),
    ],
)
def test_is_public_ip(ip, public):
    assert is_public_ip(ip) is public


def test_public_url_is_cleaned():
    url = check_url(
        "HTTPS://Example.COM/offer?utm_source=wa&id=7#top", resolver=resolver_for("93.184.215.14")
    )
    assert url == "https://example.com/offer?id=7"


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/x",
        "javascript:alert(1)",
        "http://example.com/\r\nHost: evil",
        "https://" + "a" * 3000 + ".com",
        "",
        "http://example.com:99999/",
        "https:///nohost",
    ],
)
def test_bad_urls_are_blocked(url):
    with pytest.raises(BlockedAddress):
        check_url(url, resolver=resolver_for("93.184.215.14"))


def test_private_resolution_is_blocked():
    with pytest.raises(BlockedAddress, match="non-public"):
        check_url("http://internal.example/", resolver=resolver_for("10.0.0.5"))


def test_one_private_address_among_public_ones_is_blocked():
    with pytest.raises(BlockedAddress):
        check_url("http://mixed.example/", resolver=resolver_for("93.184.215.14", "169.254.169.254"))


def test_unresolvable_host_is_blocked():
    with pytest.raises(BlockedAddress, match="cannot resolve"):
        check_url("https://no-such-host.invalid/", resolver=failing_resolver)


def test_blocked_address_is_a_value_error():
    assert issubclass(BlockedAddress, ValueError)
