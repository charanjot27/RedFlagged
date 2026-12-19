"""What counts as sensitive data, and how to recognise it without false alarms.

Every detector returns findings with a redacted preview only: the full value is never kept,
printed or logged. Card numbers must pass the Luhn check, Aadhaar numbers the Verhoeff check,
PAN numbers need a valid holder-type letter, so ordinary numbers (timestamps, order ids) are ignored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple
from urllib.parse import unquote_plus

MAX_SCAN_CHARS = 1_000_000
SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2}

LABELS = {
    "aws_access_key_id": "AWS access key",
    "aws_secret_access_key": "AWS secret key",
    "gcp_service_account": "Google Cloud service-account key",
    "azure_storage_key": "Azure storage key",
    "github_token": "GitHub token",
    "gitlab_token": "GitLab token",
    "slack_token": "Slack token",
    "stripe_key": "Stripe key",
    "openai_key": "OpenAI key",
    "anthropic_key": "Anthropic key",
    "private_key": "private key",
    "jwt": "login token (JWT)",
    "password_field": "password",
    "otp_field": "OTP / PIN",
    "cvv": "card CVV",
    "card_number": "card number",
    "aadhaar": "Aadhaar number",
    "pan": "PAN number",
    "indian_mobile": "mobile number",
    "upi_id": "UPI id",
    "ifsc": "IFSC code",
    "email": "email address",
    "dangerous_destination": "dangerous destination",
}

# A secret going to the service that issued it is normal (e.g. a GitHub token to api.github.com).
OWNERS = {
    "aws_access_key_id": ("amazonaws.com", "amazonaws.com.cn", "aws.amazon.com"),
    "aws_secret_access_key": ("amazonaws.com", "amazonaws.com.cn", "aws.amazon.com"),
    "gcp_service_account": ("googleapis.com", "google.com"),
    "azure_storage_key": ("core.windows.net", "azure.com", "azure.net"),
    "github_token": ("github.com", "githubusercontent.com"),
    "gitlab_token": ("gitlab.com",),
    "slack_token": ("slack.com",),
    "stripe_key": ("stripe.com",),
    "openai_key": ("openai.com",),
    "anthropic_key": ("anthropic.com",),
}

# Login tokens in these headers are how apps sign in; they are not leaks.
AUTH_HEADERS = frozenset({"authorization", "proxy-authorization", "cookie"})

_UPI_HANDLES = (
    "okaxis|oksbi|okhdfcbank|okicici|ybl|ibl|axl|paytm|upi|apl|yapl|ptyes|ptsbi|pthdfc|ptaxis|"
    "kotak|hdfcbank|icici|sbi|axisbank|airtel|freecharge|jio|naviaxis|yespay|abfspay|waicici|"
    "wahdfcbank|waaxis|wasbi|timecosmos|idfcbank|indus|federal|rbl|pnb|boi|cnrb|barodampay|unionbank"
)

_PATTERNS: Sequence[Tuple[str, str, "re.Pattern[str]"]] = (
    ("aws_access_key_id", "high", re.compile(r"(?<![A-Z0-9])((?:AKIA|ASIA)[A-Z0-9]{16})(?![A-Z0-9])")),
    (
        "aws_secret_access_key",
        "high",
        re.compile(
            r"(?i)(?:aws_?secret_?access_?key|secretaccesskey)[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])"
        ),
    ),
    (
        "gcp_service_account",
        "high",
        re.compile(
            r"\"type\"\s*:\s*\"service_account\"[\s\S]{0,2000}?\"private_key(?:_id)?\"\s*:\s*\"([^\"]+)\""
        ),
    ),
    ("azure_storage_key", "high", re.compile(r"(?i)AccountKey=([A-Za-z0-9+/]{80,90}={0,2})")),
    (
        "github_token",
        "high",
        re.compile(r"\b((?:gh[pousr]_[A-Za-z0-9]{36,255})|(?:github_pat_[A-Za-z0-9_]{22,255}))\b"),
    ),
    ("gitlab_token", "high", re.compile(r"\b(glpat-[A-Za-z0-9_\-]{20,})")),
    ("slack_token", "high", re.compile(r"\b(xox[baprs]-[A-Za-z0-9-]{10,})")),
    ("stripe_key", "high", re.compile(r"\b((?:sk|rk)_live_[A-Za-z0-9]{16,})")),
    ("stripe_key", "medium", re.compile(r"\b((?:sk|rk)_test_[A-Za-z0-9]{16,})")),
    ("anthropic_key", "high", re.compile(r"\b(sk-ant-[A-Za-z0-9_\-]{20,})")),
    ("openai_key", "high", re.compile(r"\b(sk-(?!ant-)(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{20,})")),
    (
        "private_key",
        "high",
        re.compile(r"(-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----)"),
    ),
    ("jwt", "medium", re.compile(r"\b(eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})")),
    (
        "password_field",
        "medium",
        re.compile(
            r"(?i)(?:^|[&?\s\"'{,])\"?(?:password|passwd|pwd|passcode)\"?\s*[:=]\s*\"?([^&\"\s,}]{1,200})"
        ),
    ),
    (
        "cvv",
        "high",
        re.compile(
            r"(?i)(?:^|[&?\s\"'{,])\"?(?:cvv2?|cvc2?|card_?security_?code)\"?\s*[:=]\s*\"?(\d{3,4})(?!\d)"
        ),
    ),
    (
        "otp_field",
        "medium",
        re.compile(
            r"(?i)(?:^|[&?\s\"'{,])\"?(?:otp|one_?time_?password|mpin|upi_?pin|pin)\"?\s*[:=]\s*\"?(\d{4,8})(?!\d)"
        ),
    ),
    (
        "upi_id",
        "medium",
        re.compile(r"(?i)(?<![\w.@-])([a-z0-9][a-z0-9._-]{1,255}@(?:" + _UPI_HANDLES + r"))(?![\w.@-])"),
    ),
    ("pan", "high", re.compile(r"(?<![A-Za-z0-9])([A-Z]{3}[ABCFGHLJPT][A-Z][0-9]{4}[A-Z])(?![A-Za-z0-9])")),
    ("ifsc", "low", re.compile(r"(?<![A-Za-z0-9])([A-Z]{4}0[A-Z0-9]{6})(?![A-Za-z0-9])")),
    (
        "email",
        "low",
        re.compile(r"(?i)(?<![\w.+-])([a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,})(?![\w-])"),
    ),
)

_AADHAAR = re.compile(r"(?<![\w-])([2-9]\d{3}[ -]?\d{4}[ -]?\d{4})(?![\w-])")
_CARD = re.compile(r"(?<![\w-])(\d(?:[ -]?\d){12,18})(?![\w-])")
_MOBILE = re.compile(r"(?<![\w+])((?:\+?91[ -]?)?[6-9]\d{4}[ -]?\d{5})(?!\w)")

_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)


def verhoeff_valid(digits: str) -> bool:
    check = 0
    for i, ch in enumerate(reversed(digits)):
        check = _VERHOEFF_D[check][_VERHOEFF_P[i % 8][int(ch)]]
    return check == 0


def luhn_valid(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _card_brand_ok(digits: str) -> bool:
    return bool(re.match(r"^(4|5[1-5]|2[2-7]|3[47]|6(?:011|5|4[4-9]|0|52)|35|30[0-5]|36|38)", digits))


def redact(value: str) -> str:
    """First four and last two characters only, never the whole value."""
    value = value.strip()
    if len(value) < 10:
        return "…"
    return f"{value[:4]}…{value[-2:]}"


@dataclass(frozen=True)
class Finding:
    kind: str
    severity: str
    where: str
    preview: str
    host: str = ""

    @property
    def label(self) -> str:
        return LABELS.get(self.kind, self.kind)

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "severity": self.severity,
            "where": self.where,
            "preview": self.preview,
            "host": self.host,
        }


def scan_text(text: str, where: str = "text") -> List[Finding]:
    """All sensitive values in ``text`` (at most 1 MB is read)."""
    if not text:
        return []
    text = text[:MAX_SCAN_CHARS]
    found: List[Finding] = []
    seen = set()

    def add(kind: str, severity: str, value: str) -> None:
        key = (kind, value)
        if key not in seen:
            seen.add(key)
            found.append(Finding(kind, severity, where, redact(value)))

    for kind, severity, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            add(kind, severity, match.group(1))
    for match in _AADHAAR.finditer(text):
        digits = re.sub(r"\D", "", match.group(1))
        if len(digits) == 12 and verhoeff_valid(digits):
            add("aadhaar", "high", digits)
    for match in _CARD.finditer(text):
        digits = re.sub(r"\D", "", match.group(1))
        if 13 <= len(digits) <= 19 and _card_brand_ok(digits) and luhn_valid(digits):
            add("card_number", "high", digits)
    for match in _MOBILE.finditer(text):
        digits = re.sub(r"\D", "", match.group(1))
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if len(digits) == 10:
            add("indian_mobile", "medium", digits)
    return found


def _decoded(text: str) -> str:
    """Form and query encodings undone, so "password=a%40b" is seen as it will be read."""
    if "%" in text or "+" in text:
        try:
            return unquote_plus(text)
        except Exception:  # pragma: no cover - unquote_plus does not raise on str
            return text
    return text


def body_text(body: object) -> str:
    if body is None:
        return ""
    if isinstance(body, (bytes, bytearray, memoryview)):
        return bytes(body[:MAX_SCAN_CHARS]).decode("utf-8", errors="ignore")
    if isinstance(body, str):
        return body[:MAX_SCAN_CHARS]
    return ""  # files and streams are not read: reading them would change what the app sends


def host_matches(host: str, suffixes: Iterable[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == s or host.endswith("." + s) for s in (x.lower().lstrip(".") for x in suffixes))


def is_local(host: str) -> bool:
    host = host.lower().strip("[]")
    local_names = ("localhost", "::1", "0.0.0.0")  # noqa: S104 - a name check, not a bind
    return host in local_names or host.startswith("127.") or host.endswith(".localhost")


def scan_request(
    host: str,
    url: str = "",
    headers: Optional[Iterable[Tuple[str, str]]] = None,
    body: object = None,
) -> List[Finding]:
    """Findings for one outgoing request, minus what is normal for that destination."""
    results: List[Finding] = []
    query = url.split("?", 1)[1] if "?" in url else ""
    if query:
        results += scan_text(_decoded(query), "url")
    for name, value in headers or ():
        lname = str(name).lower()
        if lname in _STANDARD_HEADERS:
            continue
        for f in scan_text(str(value), "header"):
            if lname in AUTH_HEADERS and f.kind == "jwt":
                continue  # signing in with a session token is normal
            results.append(f)
    text = body_text(body)
    if text:
        results += scan_text(_decoded(text), "body")
    kept = []
    for f in results:
        owners = OWNERS.get(f.kind)
        if owners and host_matches(host, owners):
            continue
        kept.append(Finding(f.kind, f.severity, f.where, f.preview, host))
    return kept


_STANDARD_HEADERS = frozenset(
    {
        "host",
        "user-agent",
        "accept",
        "accept-encoding",
        "accept-language",
        "content-type",
        "content-length",
        "connection",
        "transfer-encoding",
        "cache-control",
        "pragma",
        "origin",
        "referer",
        "te",
        "upgrade",
        "x-amz-date",
        "x-amz-content-sha256",
        "date",
        "if-none-match",
        "if-modified-since",
    }
)


def at_least(findings: Iterable[Finding], minimum: str) -> List[Finding]:
    floor = SEVERITY_ORDER.get(minimum, 1)
    return [f for f in findings if SEVERITY_ORDER.get(f.severity, 0) >= floor]
