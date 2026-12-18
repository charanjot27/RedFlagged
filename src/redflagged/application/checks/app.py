"""Component 4: fake app check. The file is read, never run.

Two independent signals, two check names:
* ``app_permissions``: what the app is able to do (read SMS, control the screen, ...).
* ``app_disguise``: an app file pretending to be a card, photo or PDF.

A "wedding card" that can read SMS is STRONG; an app pretending to be a card is a second STRONG.
"""

from __future__ import annotations

import os
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from redflagged.application.ports import BlobStore
from redflagged.domain.evidence import CheckResult, Evidence, Strength
from redflagged.domain.items import CheckName, Item


class AppReadError(Exception):
    """The file is not a readable app, or it broke a safety limit while being read."""


class AppFacts(Protocol):
    """What we learned by reading an app file (adapters/apk_reader.ApkInfo provides this)."""

    @property
    def package(self) -> str: ...
    @property
    def label(self) -> str | None: ...
    @property
    def permissions(self) -> Sequence[str]: ...
    @property
    def accessibility_services(self) -> Sequence[str]: ...
    @property
    def device_admin_receivers(self) -> Sequence[str]: ...
    @property
    def notification_listeners(self) -> Sequence[str]: ...
    @property
    def sms_receivers(self) -> Sequence[str]: ...
    @property
    def signed(self) -> bool: ...
    @property
    def debug_signed(self) -> bool: ...


class AppReader(Protocol):
    def is_app(self, data: bytes) -> bool: ...

    def read(self, data: bytes) -> AppFacts:
        """Raises AppReadError for anything unreadable or unsafe to read."""
        ...


# Abilities that let an app steal OTPs, money or control of the phone, in plain words.
DANGEROUS_ABILITIES: dict[str, str] = {
    "android.permission.READ_SMS": "read your SMS messages (including OTPs)",
    "android.permission.RECEIVE_SMS": "receive your SMS messages (including OTPs)",
    "android.permission.SEND_SMS": "send SMS messages from your phone",
    "android.permission.READ_CALL_LOG": "read your call history",
    "android.permission.CALL_PHONE": "make phone calls by itself",
    "android.permission.READ_CONTACTS": "read your contacts",
    "android.permission.SYSTEM_ALERT_WINDOW": "draw over other apps (fake login screens)",
    "android.permission.REQUEST_INSTALL_PACKAGES": "install other apps",
    "android.permission.READ_PHONE_NUMBERS": "read your phone number",
    "android.permission.BIND_ACCESSIBILITY_SERVICE": "control your screen and read what is on it",
    "android.permission.BIND_DEVICE_ADMIN": "become a device administrator (hard to remove)",
    "android.permission.BIND_NOTIFICATION_LISTENER_SERVICE": "read all your notifications (including OTPs)",
}

# Things people expect to *open*, not to install.
_DECOY_WORDS = (
    "wedding",
    "card",
    "invitation",
    "invite",
    "photo",
    "image",
    "picture",
    "pic",
    "img",
    "pdf",
    "document",
    "doc",
    "bill",
    "invoice",
    "receipt",
    "challan",
    "aadhaar",
    "aadhar",
    "pan card",
    "kyc",
    "statement",
    "ticket",
    "resume",
    "report",
    "certificate",
    "shaadi",
    "shadi",
    "nimantran",
    "nimantran patra",
    "vivah",
    "card_",
    "शादी",
    "कार्ड",
    "निमंत्रण",
    "विवाह",
    "फोटो",
    "बिल",
    "चालान",
    "ਸ਼ਾਦੀ",
    "ਕਾਰਡ",
    "ਸੱਦਾ",
)
_DECOY_RE = re.compile(
    r"(?<![a-z])(" + "|".join(re.escape(w) for w in _DECOY_WORDS) + r")(?![a-z])",
    re.IGNORECASE,
)
_DOC_EXTENSIONS = (
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".heic",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".txt",
    ".mp4",
    ".mp3",
)
_DOC_MIME_PREFIXES = ("image/", "video/", "audio/", "text/", "application/pdf", "application/msword")


def decoy_words(*texts: str | None) -> list[str]:
    """Return the decoy words found (card, photo, pdf, शादी...) in file names or labels."""
    found: list[str] = []
    for text in texts:
        if not text:
            continue
        norm = unicodedata.normalize("NFKC", text).replace("_", " ").replace("-", " ").replace(".", " ")
        for match in _DECOY_RE.finditer(norm):
            word = match.group(1).lower()
            if word not in found:
                found.append(word)
    return found


def _abilities(info: AppFacts) -> list[str]:
    abilities = [DANGEROUS_ABILITIES[p] for p in info.permissions if p in DANGEROUS_ABILITIES]
    if info.accessibility_services:
        abilities.append(DANGEROUS_ABILITIES["android.permission.BIND_ACCESSIBILITY_SERVICE"])
    if info.device_admin_receivers:
        abilities.append(DANGEROUS_ABILITIES["android.permission.BIND_DEVICE_ADMIN"])
    if info.notification_listeners:
        abilities.append(DANGEROUS_ABILITIES["android.permission.BIND_NOTIFICATION_LISTENER_SERVICE"])
    if info.sms_receivers:
        abilities.append("wake up whenever an SMS arrives")
    return list(dict.fromkeys(abilities))


def _load(blobs: BlobStore, item: Item, check: CheckName) -> tuple[bytes | None, CheckResult | None]:
    if not item.blob_key:
        return None, CheckResult.failed(check.value, "no file to read")
    try:
        return blobs.get(item.blob_key), None
    except Exception as exc:
        return None, CheckResult.failed(check.value, f"could not load the file: {exc}")


@dataclass
class AppPermissionsCheck:
    blobs: BlobStore
    reader: AppReader
    name: CheckName = CheckName.APP_PERMISSIONS

    def run(self, item: Item) -> CheckResult:
        data, failed = _load(self.blobs, item, self.name)
        if failed is not None or data is None:
            return failed or CheckResult.failed(self.name.value, "no file")
        try:
            info = self.reader.read(data)
        except AppReadError as exc:
            return CheckResult.failed(self.name.value, f"could not read the app: {exc}")

        evidence: list[Evidence] = []
        abilities = _abilities(info)
        claims = decoy_words(item.filename, info.label, info.package.replace(".", " "))
        details = {"package": info.package, "label": info.label or "", "abilities": abilities}
        if abilities and claims:
            evidence.append(
                Evidence(
                    self.name.value,
                    Strength.STRONG,
                    f"This app pretends to be a harmless file ({claims[0]}), "
                    f"but it can {'; '.join(abilities[:3])}.",
                    details,
                )
            )
        elif abilities:
            evidence.append(
                Evidence(
                    self.name.value,
                    Strength.CLUE,
                    f"This app can {'; '.join(abilities[:3])}. Some genuine apps need this too, "
                    "so only install it from the Play Store.",
                    details,
                )
            )
        if not info.signed:
            evidence.append(
                Evidence(self.name.value, Strength.CLUE, "The app is not signed by any developer.")
            )
        elif info.debug_signed:
            evidence.append(
                Evidence(
                    self.name.value,
                    Strength.CLUE,
                    "The app is signed with a test (debug) key, not a release key.",
                )
            )
        return CheckResult(
            check=self.name.value,
            completed=True,
            evidence=tuple(evidence),
            artifacts={"manifest": f"{info.package} ({len(info.permissions)} permissions)"},
        )


@dataclass
class AppDisguiseCheck:
    blobs: BlobStore
    reader: AppReader
    name: CheckName = CheckName.APP_DISGUISE

    def run(self, item: Item) -> CheckResult:
        data, failed = _load(self.blobs, item, self.name)
        if failed is not None or data is None:
            return failed or CheckResult.failed(self.name.value, "no file")
        if not self.reader.is_app(data):
            return CheckResult.failed(self.name.value, "this is not an Android app file")
        label: str | None = None
        try:
            label = self.reader.read(data).label
        except AppReadError:
            label = None  # the permissions check reports an unreadable app; disguise needs only names

        filename = item.filename or ""
        base, ext = os.path.splitext(filename.lower())
        inner_ext = os.path.splitext(base)[1]
        reasons: list[str] = []
        if ext == ".apk" and inner_ext in _DOC_EXTENSIONS:
            reasons.append(f"The file is named like a {inner_ext[1:].upper()} ({filename}) but it is an app.")
        elif ext in _DOC_EXTENSIONS:
            reasons.append(f"The file ends in {ext} but it is really an Android app.")
        if item.mime and item.mime.lower().startswith(_DOC_MIME_PREFIXES):
            reasons.append(f"The file says it is {item.mime}, but it is really an Android app.")
        words = decoy_words(filename, label)
        if words and not reasons:
            reasons.append(
                f"This is an app file pretending to be a {words[0]}. Cards and photos never need installing."
            )

        evidence = tuple(
            Evidence(self.name.value, Strength.STRONG, r, {"filename": filename, "label": label or ""})
            for r in reasons[:1]
        )
        return CheckResult(check=self.name.value, completed=True, evidence=evidence)
