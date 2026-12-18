"""Domain age from RDAP (the successor of WHOIS). A young domain is only ever a clue."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from datetime import UTC, datetime

from redflagged.domain.sites import registrable_domain

log = logging.getLogger(__name__)

RDAP_URL = "https://rdap.org/domain/{domain}"
MAX_BYTES = 512 * 1024


class RdapDomainAge:
    def __init__(self, timeout: float = 5, base_url: str = RDAP_URL) -> None:
        self.timeout = timeout
        self.base_url = base_url

    def age_days(self, domain: str) -> int | None:
        name = registrable_domain(domain)
        if not name or "." not in name or name.replace(".", "").isdigit():
            return None
        request = urllib.request.Request(  # noqa: S310 (fixed https URL)
            self.base_url.format(domain=name),
            headers={"Accept": "application/rdap+json", "User-Agent": "redflagged-rdap/1"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:  # noqa: S310 (fixed https URL)
                data = json.loads(resp.read(MAX_BYTES))
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            log.info("rdap lookup failed for %s: %s", name, exc)
            return None
        return age_from_rdap(data, datetime.now(UTC))


def age_from_rdap(data: object, now: datetime) -> int | None:
    if not isinstance(data, dict):
        return None
    for event in data.get("events") or []:
        if isinstance(event, dict) and event.get("eventAction") == "registration":
            try:
                registered = datetime.fromisoformat(str(event["eventDate"]).replace("Z", "+00:00"))
            except (KeyError, ValueError):
                return None
            if registered.tzinfo is None:
                registered = registered.replace(tzinfo=UTC)
            return max(0, (now - registered).days)
    return None
