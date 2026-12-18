"""Known genuine sites and look-alike detection. Standard library only.

Matching is always on the exact registrable domain ("sbi.co.in"), never on a piece of text:
"sbi.co.in.kyc-update.xyz" is not SBI.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

# A small subset of the public suffix list: enough for the sites we protect and common scam hosts.
_MULTI_PART_SUFFIXES = frozenset(
    {
        "co.in",
        "gov.in",
        "nic.in",
        "ac.in",
        "org.in",
        "net.in",
        "firm.in",
        "gen.in",
        "ind.in",
        "res.in",
        "edu.in",
        "mil.in",
        "co.uk",
        "org.uk",
        "gov.uk",
        "ac.uk",
        "com.au",
        "net.au",
        "org.au",
        "gov.au",
        "co.nz",
        "com.sg",
        "com.br",
        "co.jp",
        "com.cn",
        "co.za",
        "com.pk",
        "com.bd",
        "com.np",
        "gov.bd",
        "com.my",
        "co.id",
        "github.io",
        "netlify.app",
        "vercel.app",
        "pages.dev",
        "web.app",
        "firebaseapp.com",
        "herokuapp.com",
        "blogspot.com",
        "azurewebsites.net",
        "cloudfront.net",
        "appspot.com",
        "ngrok.io",
        "ngrok-free.app",
        "glitch.me",
        "repl.co",
        "000webhostapp.com",
        "weebly.com",
        "wixsite.com",
        "s3.amazonaws.com",
    }
)

# Characters that look like Latin letters, and digit swaps scammers use.
_HOMOGLYPHS = {
    "а": "a",
    "е": "e",
    "о": "o",
    "р": "p",
    "с": "c",
    "х": "x",
    "у": "y",
    "і": "i",
    "ӏ": "l",
    "ј": "j",
    "ѕ": "s",
    "ԁ": "d",
    "ɡ": "g",
    "ո": "n",
    "ν": "v",
    "ο": "o",
    "α": "a",
    "ι": "i",
    "κ": "k",
    "τ": "t",
    "0": "o",
    "1": "l",
    "3": "e",
    "5": "s",
    "7": "t",
    "@": "a",
    "$": "s",
}
_MULTI_GLYPHS = (("rn", "m"), ("vv", "w"), ("cl", "d"))


def _to_unicode(label: str) -> str:
    if label.startswith("xn--"):
        try:
            return label.encode("ascii").decode("idna")
        except UnicodeError:
            return label
    return label


def normalise_host(host: str) -> str:
    host = host.strip().strip("[]").rstrip(".").lower()
    if "@" in host:
        host = host.rsplit("@", 1)[1]
    return host.split(":", 1)[0] if host.count(":") == 1 else host


def registrable_domain(host: str) -> str:
    """ "login.sbi.co.in" -> "sbi.co.in". IP addresses are returned unchanged."""
    host = normalise_host(host)
    labels = [label for label in host.split(".") if label]
    if len(labels) <= 2 or all(label.isdigit() for label in labels):
        return ".".join(labels)
    for size in (3, 2):
        suffix = ".".join(labels[-size:])
        if suffix in _MULTI_PART_SUFFIXES and len(labels) > size:
            return ".".join(labels[-(size + 1) :])
    return ".".join(labels[-2:])


def skeleton(text: str) -> str:
    """Collapse look-alike characters so "sbі" (Cyrillic і) and "5bi" both read as "sbi"."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = "".join(_HOMOGLYPHS.get(ch, ch) for ch in text)
    text = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))
    for many, one in _MULTI_GLYPHS:
        text = text.replace(many, one)
    return text


def edit_distance(a: str, b: str, limit: int = 3) -> int:
    """Damerau-Levenshtein (optimal string alignment), stopping early above ``limit``."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


# Full names people see on a page, mapped to the genuine site that owns them.
_BRAND_PHRASES = {
    "state bank of india": "sbi.co.in",
    "punjab national bank": "pnbindia.in",
    "bank of baroda": "bankofbaroda.in",
    "canara bank": "canarabank.com",
    "union bank of india": "unionbankofindia.co.in",
    "axis bank": "axisbank.com",
    "kotak mahindra": "kotak.com",
    "reserve bank of india": "rbi.org.in",
    "income tax department": "incometax.gov.in",
    "india post": "indiapost.gov.in",
    "unique identification authority": "uidai.gov.in",
    "भारतीय स्टेट बैंक": "sbi.co.in",
    "आयकर विभाग": "incometax.gov.in",
    "भारतीय रिज़र्व बैंक": "rbi.org.in",
}
_WORD_RE = re.compile(r"[\w]+", re.UNICODE)


def _label_of(domain: str) -> str:
    return domain.split(".", 1)[0]


@dataclass
class GenuineSites:
    """Registrable domains we know to be genuine, and the brand words they own."""

    domains: frozenset[str]
    brands: dict[str, str] = field(default_factory=dict)  # brand word -> genuine domain

    @classmethod
    def from_lines(cls, lines: list[str]) -> GenuineSites:
        domains: set[str] = set()
        brands: dict[str, str] = {}
        for raw in lines:
            line = raw.split("#", 1)[0].strip().lower()
            if not line:
                continue
            parts = line.split()
            domain = registrable_domain(parts[0])
            domains.add(domain)
            for word in parts[1].split(",") if len(parts) > 1 else []:
                if word and word not in brands:
                    brands[word] = domain
        return cls(domains=frozenset(domains), brands=brands)

    @classmethod
    def from_file(cls, path: str | Path) -> GenuineSites:
        return cls.from_lines(Path(path).read_text(encoding="utf-8").splitlines())

    @classmethod
    def default(cls) -> GenuineSites:
        text = resources.files("redflagged").joinpath("data/genuine_sites.txt").read_text(encoding="utf-8")
        return cls.from_lines(text.splitlines())

    def is_genuine(self, host: str) -> bool:
        return registrable_domain(host) in self.domains

    def lookalike_of(self, host: str) -> str | None:
        """The genuine domain ``host`` imitates, or None. Genuine hosts never look alike."""
        host = normalise_host(host)
        if not host or self.is_genuine(host):
            return None
        reg = registrable_domain(host)
        labels = [_to_unicode(label) for label in host.split(".")]
        reg_label = skeleton(_to_unicode(_label_of(reg)))

        # 1. Brand words inside the host: "sbi-kyc-update.com", "hdfcbank.secure-login.xyz".
        raw_tokens = {tok for label in labels for tok in label.replace("_", "-").split("-") if tok}
        tokens = raw_tokens | {skeleton(tok) for tok in raw_tokens}
        squashed = [skeleton(label.replace("-", "")) for label in labels]
        for brand, domain in self.brands.items():
            if brand in tokens:
                return domain
            if len(brand) >= 5 and any(brand in label for label in squashed):
                return domain
            if len(brand) >= 5 and any(edit_distance(tok, brand, 1) <= 1 for tok in tokens):
                return domain

        # 2. The registrable name is a near-copy of a genuine one: "paytrn", "icicl", "amaz0n".
        #    Closest match wins; ties go to the genuine site with the same ending (".in").
        suffix = reg.split(".", 1)[1] if "." in reg else ""
        best: tuple[int, int, str] | None = None
        for domain in sorted(self.domains):
            genuine_label = _label_of(domain)
            if len(genuine_label) < 5 or genuine_label == _label_of(reg):
                continue
            allowed = 2 if len(genuine_label) >= 8 else 1
            distance = 0 if reg_label == genuine_label else edit_distance(reg_label, genuine_label, allowed)
            if distance <= allowed:
                rank = (distance, 0 if domain.split(".", 1)[1] == suffix else 1, domain)
                best = rank if best is None else min(best, rank)
        if best is not None:
            return best[2]
        return None

    def brand_named_in(self, text: str) -> str | None:
        """The genuine site whose brand a page names ("SBI", "Paytm KYC"), or None."""
        lowered = text.lower()
        for phrase, domain in _BRAND_PHRASES.items():
            if phrase in lowered and domain in self.domains:
                return domain
        words = set(_WORD_RE.findall(lowered))
        for brand, domain in self.brands.items():
            if brand in words:
                return domain
        return None
