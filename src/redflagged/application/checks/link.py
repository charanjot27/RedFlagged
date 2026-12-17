"""Component 3, part two: open the link in a throwaway phone browser and watch it.

Proof: a page that is not a known genuine site takes a fake OTP, PIN, password or card number.
Genuine sites are opened without bait: we never feed fake details to a real bank.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlsplit

from redflagged.application.checks.base import timed
from redflagged.application.ports import SandboxRunner, SandboxTask, TransientError
from redflagged.domain.evidence import CheckResult, Evidence, Strength
from redflagged.domain.items import CheckName, Item
from redflagged.domain.sites import GenuineSites, registrable_domain

log = logging.getLogger(__name__)

SENSITIVE_FIELDS = {
    "otp": "OTP",
    "pin": "PIN",
    "card": "card number",
    "cvv": "card CVV",
    "password": "password",
    "aadhaar": "Aadhaar number",
    "upi_pin": "UPI PIN",
}
EMPTY_PAGE_CHARS = 30

UrlGuard = Callable[[str], str]


def _default_guard() -> UrlGuard:
    # The application layer only needs "a function that refuses non-public addresses".
    from redflagged.adapters.netguard import check_url

    return check_url


class LinkCheck:
    name = CheckName.LINK

    def __init__(
        self,
        runner: SandboxRunner,
        genuine: GenuineSites,
        timeout_seconds: int = 90,
        guard: UrlGuard | None = None,
    ) -> None:
        self.runner = runner
        self.genuine = genuine
        self.timeout_seconds = timeout_seconds
        self.guard = guard or _default_guard()

    def run(self, item: Item) -> CheckResult:
        return timed(self.name, lambda: self._run(item))

    def _run(self, item: Item) -> CheckResult:
        if not item.url:
            return CheckResult.failed(self.name.value, "no link to check")
        try:
            url = self.guard(item.url)
        except ValueError as exc:  # BlockedAddress is a ValueError
            return CheckResult(
                self.name.value,
                completed=False,
                evidence=(
                    Evidence(
                        self.name.value,
                        Strength.CLUE,
                        "We could not open this link safely (it points to a private or unknown address).",
                    ),
                ),
                error=str(exc),
            )

        host = urlsplit(url).hostname or ""
        genuine = self.genuine.is_genuine(host)
        task = SandboxTask(
            kind="link",
            job_id=item.extra.get("job_id") or f"link_{uuid.uuid4().hex[:16]}",
            inputs={"url": url, "bait": not genuine, "max_steps": 3},
            timeout_seconds=self.timeout_seconds,
        )
        try:
            report = self.runner.run(task)
        except TransientError:
            raise
        except TimeoutError:
            return CheckResult.failed(self.name.value, "the page took too long")
        except Exception as exc:
            log.exception("sandbox run failed")
            return CheckResult.failed(self.name.value, f"sandbox error: {type(exc).__name__}: {exc}")
        return self.judge(url, genuine, report)

    def judge(self, url: str, genuine: bool, report: Mapping[str, Any]) -> CheckResult:
        """Turn the sandbox's raw observations into evidence. Malformed reports fail the check."""
        if not isinstance(report, Mapping):
            return CheckResult.failed(self.name.value, "sandbox report is not an object")
        video_key = str(report["video_key"]) if report.get("video_key") else None
        found: list[Evidence] = []

        def add(strength: Strength, reason: str, **details: str) -> None:
            found.append(Evidence(self.name.value, strength, reason, details))

        title = str(report.get("title") or "")
        text = str(report.get("text_excerpt") or "")
        final_url = str(report.get("final_url") or "")
        error = report.get("error")
        if not final_url:
            return CheckResult(
                self.name.value,
                completed=False,
                evidence=(Evidence(self.name.value, Strength.CLUE, "We could not open the page."),),
                video_key=video_key,
                error=str(error or "page did not load"),
            )

        original_domain = registrable_domain(urlsplit(url).hostname or "")
        final_host = urlsplit(final_url).hostname or ""
        final_genuine = self.genuine.is_genuine(final_host)

        leaks = report.get("bait_leaks") or []
        if not isinstance(leaks, list):
            return CheckResult.failed(self.name.value, "bait_leaks is not a list")
        if not genuine:
            for leak in leaks[:5]:
                if not isinstance(leak, Mapping):
                    continue
                field = str(leak.get("field") or "detail")
                label = SENSITIVE_FIELDS.get(field, field.replace("_", " "))
                to_host = str(leak.get("host") or "another website")
                add(
                    Strength.PROOF,
                    f"The page sent the fake {label} we typed to {to_host}.",
                    field=field,
                    host=to_host,
                )

        asked = _asked_fields(report.get("forms"))
        sensitive = [SENSITIVE_FIELDS[f] for f in asked if f in SENSITIVE_FIELDS]
        brand = self.genuine.brand_named_in(f"{title}\n{text}")
        if sensitive and not final_genuine:
            what = ", ".join(sorted(set(sensitive)))
            if brand and registrable_domain(final_host) != brand:
                add(
                    Strength.STRONG,
                    f"The page asks for your {what} and claims to be {brand}, but it is not {brand}.",
                    asked=what,
                    claims=brand,
                )
            else:
                add(Strength.CLUE, f"The page asks for your {what}.", asked=what)

        final_domain = registrable_domain(final_host)
        if final_domain and final_domain != original_domain and not final_genuine:
            target = self.genuine.lookalike_of(final_host)
            if target:
                add(
                    Strength.STRONG,
                    f"The link sends you on to {final_domain}, which imitates {target}.",
                    final=final_domain,
                    imitates=target,
                )

        blocked = report.get("blocked_requests") or []
        if isinstance(blocked, list) and blocked:
            add(Strength.CLUE, "The page tried to reach addresses inside a private network.")

        if len(text.strip()) < EMPTY_PAGE_CHARS and not asked:
            add(Strength.CLUE, "The page looked empty. It may be hiding from automatic checks.")

        if error:
            # It loaded, then something broke mid-way: report what we saw, but as a failed check.
            clues = tuple(e for e in found if e.strength is Strength.CLUE)
            strong = [e for e in found if e.strength is not Strength.CLUE]
            if not strong:
                return CheckResult(self.name.value, False, clues, video_key=video_key, error=str(error)[:500])
        return CheckResult(self.name.value, True, tuple(found), video_key=video_key)


def _asked_fields(forms: object) -> list[str]:
    fields: list[str] = []
    if isinstance(forms, list):
        for form in forms:
            if isinstance(form, Mapping) and isinstance(form.get("fields"), list):
                fields += [str(f) for f in form["fields"]]
    return fields
