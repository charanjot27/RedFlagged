"""Stops a link from pointing us inside our own network (SSRF).

Every address a host resolves to must be public. Call this before the first request and again
after every redirect; the sandbox proxy repeats the check at connect time against DNS rebinding.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from redflagged.domain.fingerprint import clean_url

MAX_URL_LENGTH = 2048
ALLOWED_SCHEMES = frozenset({"http", "https"})

Resolver = Callable[..., list[tuple[Any, ...]]]


class BlockedAddress(ValueError):
    """The address is not one we are willing to open."""


def is_public_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address):
        mapped = addr.ipv4_mapped or addr.sixtofour
        if mapped is not None:
            return is_public_ip(str(mapped))
        if addr.teredo is not None:
            return False
    return bool(addr.is_global) and not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def resolve_host(host: str, resolver: Resolver = socket.getaddrinfo) -> list[str]:
    try:
        infos = resolver(host, None, 0, socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError) as exc:
        raise BlockedAddress(f"cannot resolve {host!r}: {exc}") from exc
    ips = sorted({str(info[4][0]) for info in infos})
    if not ips:
        raise BlockedAddress(f"{host!r} has no address")
    return ips


def check_host(host: str, resolver: Resolver = socket.getaddrinfo) -> list[str]:
    """Resolve ``host`` and require every address to be public. Returns the addresses."""
    host = host.strip("[]").rstrip(".").lower()
    if not host:
        raise BlockedAddress("missing host")
    ips = resolve_host(host, resolver)
    bad = [ip for ip in ips if not is_public_ip(ip)]
    if bad:
        raise BlockedAddress(f"{host} points to a non-public address ({', '.join(bad)})")
    return ips


def check_url(url: str, resolver: Resolver = socket.getaddrinfo) -> str:
    """Return the cleaned URL if it is safe to open from the sandbox, else raise BlockedAddress."""
    if not url or len(url) > MAX_URL_LENGTH:
        raise BlockedAddress("address is empty or too long")
    if any(ch in url for ch in "\r\n\t\x00"):
        raise BlockedAddress("address contains control characters")
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError as exc:
        raise BlockedAddress(f"malformed address: {exc}") from exc
    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        raise BlockedAddress(f"only http and https are allowed, not {parts.scheme or 'none'!r}")
    if port is not None and not 1 <= port <= 65535:
        raise BlockedAddress("bad port")
    check_host(parts.hostname or "", resolver)
    return clean_url(url)
