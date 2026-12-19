"""What a user can send us, and which checks each kind of item needs (the manager's routing table)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from enum import StrEnum


class ItemKind(StrEnum):
    TEXT = "text"
    LINK = "link"
    APP = "app"
    PHOTO = "photo"
    VIDEO = "video"
    TOOL = "tool"


class CheckName(StrEnum):
    """Independent signal sources. Two STRONG signals must come from two different names."""

    CALL = "call"  # 1
    MESSAGE = "message"  # 2
    LINK = "link"  # 3: the throwaway browser
    LINK_DOMAIN = "link_domain"  # 3: address look-alike and age, no browser needed
    APP_PERMISSIONS = "app_permissions"  # 4
    APP_DISGUISE = "app_disguise"  # 4
    NEWS = "news"  # 5
    CHEAPFAKE = "cheapfake"  # 6
    MORPH = "morph"  # 7
    DEEPFAKE = "deepfake"  # 8
    TOOL = "tool"  # 9: watched running
    TOOL_TEXT = "tool_text"  # 9: hidden orders in skill / MCP text
    CELEB_ENDORSEMENT = "celeb_endorsement"  # 6: a famous face selling money offers (Rekognition)
    MALWARE_SCAN = "malware_scan"  # 4/9: Amazon GuardDuty scanned the uploaded file


#: Checks that only run where their service is switched on. ``checks_for`` never routes an optional
#: check unless the caller says it is enabled, so a missing service never turns answers into Not sure.
OPTIONAL_CHECKS: frozenset[CheckName] = frozenset({CheckName.CELEB_ENDORSEMENT, CheckName.MALWARE_SCAN})

#: Checks that run untrusted content and must use a throwaway computer.
SANDBOX_CHECKS: frozenset[CheckName] = frozenset({CheckName.LINK, CheckName.TOOL})

_URL_RE = re.compile(r"""(?i)\b((?:https?://|www\.)[^\s<>"'`]+)""")
# Links written without http:// or www., as in many SMS ("sbi-kyc.xyz/login"). Only common
# top-level domains, so ordinary words with a full stop ("e.g.", "Rs.500") are not mistaken for links.
_BARE_LINK_RE = re.compile(
    r"""(?i)(?<![@\w.-])((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"""
    r"""(?:com|in|net|org|info|xyz|top|site|online|live|shop|club|link|app|io|co|cc|me|ly|biz|vip|"""
    r"""icu|buzz|today|support|click|example)(?:/[^\s<>"'`]*)?)(?![\w@-])"""
)

#: Set on items that are pictures of text (see application/screenshot.py).
SCREENSHOT_FLAG = "screenshot"
_CLAIM_HINTS = re.compile(
    r"(?i)\b(government|sarkar|सरकार|ਸਰਕਾਰ|minister|मंत्री|scheme|yojana|योजना|vaccine|टीका|announced|"
    r"breaking|ban|banned|free|rbi|modi|police|court|army|died|dead|confirmed|proof|viral|"
    r"\d{1,3}\s?%|₹\s?\d|rs\.?\s?\d|crore|lakh)\b"
)


@dataclass(frozen=True)
class Item:
    """One thing to check. Large content (files) lives in the blob store; only its key is here."""

    kind: ItemKind
    text: str | None = None
    url: str | None = None
    blob_key: str | None = None
    filename: str | None = None
    mime: str | None = None
    size_bytes: int | None = None
    caption: str | None = None
    declared_purpose: str | None = None
    language: str = "en"
    extra: dict[str, str] = field(default_factory=dict)

    def with_url(self, url: str) -> Item:
        return replace(self, url=url)


def extract_urls(text: str) -> list[str]:
    text = text or ""
    urls = []
    for raw in _URL_RE.findall(text):
        url = raw.rstrip(".,);:!?]}'\"")
        if url.lower().startswith("www."):
            url = "https://" + url
        urls.append(url)
    rest = _URL_RE.sub(" ", text)  # bare links only outside links already found
    for raw in _BARE_LINK_RE.findall(rest):
        urls.append("https://" + raw.rstrip(".,);:!?]}'\""))
    return urls


def makes_a_claim(text: str) -> bool:
    """Cheap test for "does this forward state something checkable?" Tone alone never decides."""
    if not text or len(text.split()) < 6:
        return False
    return bool(_CLAIM_HINTS.search(text))


def checks_for(item: Item, enabled: frozenset[CheckName] = frozenset()) -> list[CheckName]:
    """Section 8.12: start only the checks an item needs. ``enabled``: optional checks switched on."""
    names = _core_checks(item)
    if CheckName.CELEB_ENDORSEMENT in enabled and item.kind is ItemKind.PHOTO:
        names.append(CheckName.CELEB_ENDORSEMENT)
    if CheckName.MALWARE_SCAN in enabled and item.kind in (ItemKind.APP, ItemKind.TOOL) and item.blob_key:
        names.append(CheckName.MALWARE_SCAN)
    return names


def _core_checks(item: Item) -> list[CheckName]:
    match item.kind:
        case ItemKind.TEXT:
            names = [CheckName.MESSAGE]
            if makes_a_claim(item.text or ""):
                names.append(CheckName.NEWS)
            if item.url:
                names += [CheckName.LINK_DOMAIN, CheckName.LINK]
            return names
        case ItemKind.LINK:
            names = [CheckName.LINK_DOMAIN, CheckName.LINK]
            if item.text:
                names.insert(0, CheckName.MESSAGE)
            return names
        case ItemKind.APP:
            return [CheckName.APP_PERMISSIONS, CheckName.APP_DISGUISE]
        case ItemKind.PHOTO:
            # A screenshot of text is judged by its words; a photo by where it came from.
            names = [] if item.extra.get(SCREENSHOT_FLAG) else [CheckName.CHEAPFAKE, CheckName.MORPH]
            if item.text:
                names.append(CheckName.MESSAGE)
                if makes_a_claim(item.text):
                    names.append(CheckName.NEWS)
            if item.url:
                names += [CheckName.LINK_DOMAIN, CheckName.LINK]
            return names or [CheckName.CHEAPFAKE, CheckName.MORPH]
        case ItemKind.VIDEO:
            return [CheckName.CHEAPFAKE, CheckName.DEEPFAKE]
        case ItemKind.TOOL:
            return [CheckName.TOOL_TEXT, CheckName.TOOL]
    raise ValueError(f"unknown item kind: {item.kind}")


def item_to_dict(item: Item) -> dict[str, object]:
    return {
        "kind": item.kind.value,
        "text": item.text,
        "url": item.url,
        "blob_key": item.blob_key,
        "filename": item.filename,
        "mime": item.mime,
        "size_bytes": item.size_bytes,
        "caption": item.caption,
        "declared_purpose": item.declared_purpose,
        "language": item.language,
        "extra": dict(item.extra),
    }


def item_from_dict(data: dict[str, object]) -> Item:
    def opt(key: str) -> str | None:
        value = data.get(key)
        return None if value is None else str(value)

    size = data.get("size_bytes")
    extra = data.get("extra") or {}
    return Item(
        kind=ItemKind(str(data["kind"])),
        text=opt("text"),
        url=opt("url"),
        blob_key=opt("blob_key"),
        filename=opt("filename"),
        mime=opt("mime"),
        size_bytes=int(size) if isinstance(size, (int, float, str)) and str(size).isdigit() else None,
        caption=opt("caption"),
        declared_purpose=opt("declared_purpose"),
        language=str(data.get("language") or "en"),
        extra={str(k): str(v) for k, v in dict(extra).items()},  # type: ignore[call-overload]
    )
