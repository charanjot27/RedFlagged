"""Component 3, part one: judge the address itself, without opening it.

Signals: look-alike of a genuine brand (STRONG), a real website hidden after "@" (STRONG),
punycode, bare IP addresses and very young domains (CLUE). A genuine site gives no evidence.

An address that points inside a private network gives a CLUE and the check still completes:
the throwaway browser (LinkCheck) refuses to open it and reports itself as failed, so the
overall answer is Not sure.
"""

from __future__ import annotations

import ipaddress
import logging
from urllib.parse import urlsplit

from redflagged.application.checks.base import timed
from redflagged.application.ports import DomainAge
from redflagged.domain.evidence import CheckResult, Evidence, Strength
from redflagged.domain.items import CheckName, Item
from redflagged.domain.sites import GenuineSites, registrable_domain

log = logging.getLogger(__name__)

YOUNG_DOMAIN_DAYS = 90


class LinkDomainCheck:
    name = CheckName.LINK_DOMAIN

    def __init__(self, genuine: GenuineSites, domain_age: DomainAge | None = None) -> None:
        self.genuine = genuine
        self.domain_age = domain_age

    def run(self, item: Item) -> CheckResult:
        return timed(self.name, lambda: self._run(item))

    def _run(self, item: Item) -> CheckResult:
        if not item.url:
            return CheckResult.failed(self.name.value, "no link to check")
        try:
            parts = urlsplit(item.url.strip())
            host = (parts.hostname or "").lower().rstrip(".")
            userinfo = parts.netloc.rsplit("@", 1)[0] if "@" in parts.netloc else ""
        except ValueError as exc:
            return CheckResult.failed(self.name.value, f"malformed address: {exc}")
        if not host:
            return CheckResult.failed(self.name.value, "the address has no website name")

        found: list[Evidence] = []

        def add(strength: Strength, reason: str, **details: str) -> None:
            found.append(Evidence(self.name.value, strength, reason, details))

        if userinfo:
            fake = userinfo.split(":", 1)[0]
            if "." in fake:
                add(
                    Strength.STRONG,
                    f"The link starts with “{fake}” but really opens {host}.",
                    shown=fake,
                    real=host,
                )
            else:
                add(Strength.CLUE, "The link carries a hidden user name before the website name.")

        ip = _ip_literal(host)
        if ip is not None:
            if not ip.is_global or ip.is_private:
                add(Strength.CLUE, "The link points inside a private network. We did not open it.")
            else:
                add(
                    Strength.CLUE, "The link uses a bare number address instead of a website name.", host=host
                )
            return CheckResult(self.name.value, True, tuple(found))

        if self.genuine.is_genuine(host) and not userinfo:
            return CheckResult(self.name.value, True, ())

        target = self.genuine.lookalike_of(host)
        domain = registrable_domain(host)
        if target:
            add(
                Strength.STRONG,
                f"The address looks like {target}, but it is a different website ({domain}).",
                imitates=target,
                domain=domain,
            )
        elif any(label.startswith("xn--") for label in host.split(".")):
            add(Strength.CLUE, "The website name uses unusual look-alike characters.", domain=domain)

        if self.domain_age is not None and not self.genuine.is_genuine(host):
            try:
                age = self.domain_age.age_days(domain)
            except Exception:
                log.exception("domain age lookup crashed")
                age = None
            if age is not None and age < YOUNG_DOMAIN_DAYS:
                add(Strength.CLUE, f"This website was created only {age} days ago.", age_days=str(age))

        return CheckResult(self.name.value, True, tuple(found))


def _ip_literal(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip
