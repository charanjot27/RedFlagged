"""Read an Android app file (.apk) without running it (component 4).

Files can be built to crash or exhaust scanners, so every step has a limit: file size, number of
entries, total and per-entry unpacked size, compression ratio, and wall-clock time. The manifest is
stored as Android binary XML (AXML); we parse it ourselves so no third-party code touches the file.
If ``androguard`` is installed it is used only to read the signing certificate's subject.
"""

from __future__ import annotations

import re
import struct
import time
import zipfile
from dataclasses import dataclass, field
from io import BytesIO

from redflagged.application.checks.app import AppReadError

ANDROID_NS = "http://schemas.android.com/apk/res/android"

# Framework resource ids for attributes, used when an obfuscated APK strips attribute names.
_ATTR_BY_RESOURCE_ID = {
    0x01010001: "label",
    0x01010003: "name",
    0x01010006: "permission",
    0x0101021B: "versionCode",
    0x0101021C: "versionName",
}

_ACCESSIBILITY = "android.permission.BIND_ACCESSIBILITY_SERVICE"
_DEVICE_ADMIN = "android.permission.BIND_DEVICE_ADMIN"
_NOTIFICATION_LISTENER = "android.permission.BIND_NOTIFICATION_LISTENER_SERVICE"
_SMS_ACTIONS = frozenset(
    {"android.provider.Telephony.SMS_RECEIVED", "android.provider.Telephony.SMS_DELIVER"}
)
_CERT_RE = re.compile(r"^META-INF/[^/]+\.(RSA|DSA|EC)$", re.IGNORECASE)
_URL_RE = re.compile(rb"https?://[\x21-\x7e]{4,200}")

# AXML chunk types
_RES_XML = 0x0003
_RES_STRING_POOL = 0x0001
_RES_XML_RESOURCE_MAP = 0x0180
_RES_XML_START_ELEMENT = 0x0102
_RES_XML_END_ELEMENT = 0x0103
_UTF8_FLAG = 0x100
_TYPE_STRING = 0x03
_NO_INDEX = 0xFFFFFFFF


class ApkError(AppReadError):
    """The file is not a readable app, or it broke one of our safety limits."""


@dataclass(frozen=True)
class ApkLimits:
    max_file_bytes: int = 100 * 1024 * 1024
    max_entries: int = 10_000
    max_total_uncompressed: int = 600 * 1024 * 1024
    max_entry_uncompressed: int = 200 * 1024 * 1024
    max_ratio: int = 200  # unpacked / packed, for entries over 1 MB
    max_manifest_bytes: int = 4 * 1024 * 1024
    max_dex_scan_bytes: int = 64 * 1024 * 1024
    max_urls: int = 200
    max_seconds: float = 20.0


@dataclass(frozen=True)
class ApkInfo:
    package: str
    label: str | None
    version_name: str | None
    permissions: tuple[str, ...]
    accessibility_services: tuple[str, ...]
    device_admin_receivers: tuple[str, ...]
    notification_listeners: tuple[str, ...]
    sms_receivers: tuple[str, ...]
    signed: bool
    cert_files: tuple[str, ...]
    debug_signed: bool
    cert_subject: str | None
    urls: tuple[str, ...]
    entry_count: int
    androguard_used: bool = False

    def to_dict(self) -> dict[str, object]:
        return {k: list(v) if isinstance(v, tuple) else v for k, v in self.__dict__.items()}


def is_apk(data: bytes) -> bool:
    """Cheap test: a zip that holds an AndroidManifest.xml."""
    if not data.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(BytesIO(data)) as zf:
            return "AndroidManifest.xml" in zf.namelist()
    except (zipfile.BadZipFile, ValueError, OSError):
        return False


def read_apk(data: bytes, limits: ApkLimits = ApkLimits()) -> ApkInfo:
    deadline = time.monotonic() + limits.max_seconds
    if len(data) > limits.max_file_bytes:
        raise ApkError(f"file is larger than {limits.max_file_bytes // (1024 * 1024)} MB")
    try:
        zf = zipfile.ZipFile(BytesIO(data))
    except (zipfile.BadZipFile, ValueError, OSError) as exc:
        raise ApkError(f"not a zip file: {exc}") from exc

    with zf:
        infos = zf.infolist()
        _check_entries(infos, limits)
        names = {i.filename for i in infos}
        if "AndroidManifest.xml" not in names:
            raise ApkError("no AndroidManifest.xml: this is not an Android app")
        manifest = _read_member(zf, "AndroidManifest.xml", limits.max_manifest_bytes, limits)
        parsed = _parse_manifest(manifest)

        cert_files = tuple(sorted(n for n in names if _CERT_RE.match(n)))
        debug_signed = False
        for name in cert_files:
            cert = _read_member(zf, name, 1024 * 1024, limits)
            if b"Android Debug" in cert:
                debug_signed = True
        urls = _scan_dex_urls(zf, infos, limits, deadline)

    cert_subject, androguard_used = _androguard_subject(data)
    if cert_subject and "Android Debug" in cert_subject:
        debug_signed = True
    return ApkInfo(
        package=parsed.package,
        label=parsed.label,
        version_name=parsed.version_name,
        permissions=tuple(sorted(parsed.permissions)),
        accessibility_services=tuple(parsed.accessibility),
        device_admin_receivers=tuple(parsed.device_admin),
        notification_listeners=tuple(parsed.notification_listeners),
        sms_receivers=tuple(parsed.sms_receivers),
        signed=bool(cert_files) or cert_subject is not None,
        cert_files=cert_files,
        debug_signed=debug_signed,
        cert_subject=cert_subject,
        urls=urls,
        entry_count=len(infos),
        androguard_used=androguard_used,
    )


# --- zip safety --------------------------------------------------------------------------------


def _check_entries(infos: list[zipfile.ZipInfo], limits: ApkLimits) -> None:
    if len(infos) > limits.max_entries:
        raise ApkError(f"too many entries ({len(infos)})")
    total = 0
    for info in infos:
        name = info.filename
        if name.startswith(("/", "\\")) or "\\" in name or ".." in name.split("/") or ":" in name:
            raise ApkError(f"entry with a path trick: {name!r}")
        if info.file_size > limits.max_entry_uncompressed:
            raise ApkError(f"entry too large when unpacked: {name!r}")
        if info.file_size > 1024 * 1024 and info.file_size > limits.max_ratio * max(info.compress_size, 1):
            raise ApkError(f"entry is a compression bomb: {name!r}")
        total += info.file_size
    if total > limits.max_total_uncompressed:
        raise ApkError("app unpacks to more than our size limit")


def _read_member(zf: zipfile.ZipFile, name: str, cap: int, limits: ApkLimits) -> bytes:
    """Read at most ``cap`` bytes; declared sizes can lie, so count what really comes out."""
    out = bytearray()
    try:
        with zf.open(name) as fh:
            while chunk := fh.read(64 * 1024):
                out += chunk
                if len(out) > cap:
                    raise ApkError(f"{name} is larger than allowed")
    except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError, RuntimeError) as exc:
        raise ApkError(f"cannot read {name}: {exc}") from exc
    return bytes(out)


def _scan_dex_urls(
    zf: zipfile.ZipFile, infos: list[zipfile.ZipInfo], limits: ApkLimits, deadline: float
) -> tuple[str, ...]:
    found: list[str] = []
    seen: set[str] = set()
    budget = limits.max_dex_scan_bytes
    for info in infos:
        if not re.fullmatch(r"classes\d*\.dex", info.filename) or budget <= 0:
            continue
        data = _read_member(zf, info.filename, limits.max_entry_uncompressed, limits)[:budget]
        budget -= len(data)
        for match in _URL_RE.finditer(data):
            url = match.group(0).decode("ascii", "replace").rstrip("\"'),;")
            if url not in seen:
                seen.add(url)
                found.append(url)
                if len(found) >= limits.max_urls:
                    return tuple(found)
        if time.monotonic() > deadline:
            raise ApkError("time limit reached while reading the app")
    return tuple(found)


def _androguard_subject(data: bytes) -> tuple[str | None, bool]:
    try:
        from androguard.core.apk import APK  # type: ignore[import-not-found]
    except ImportError:
        return None, False
    try:
        apk = APK(data, raw=True)
        certs = apk.get_certificates()
        if not certs:
            return None, True
        return str(certs[0].subject.human_friendly), True
    except Exception:
        return None, False


# --- binary XML ----------------------------------------------------------------------------------


@dataclass
class _Manifest:
    package: str = ""
    label: str | None = None
    version_name: str | None = None
    permissions: set[str] = field(default_factory=set)
    accessibility: list[str] = field(default_factory=list)
    device_admin: list[str] = field(default_factory=list)
    notification_listeners: list[str] = field(default_factory=list)
    sms_receivers: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Element:
    name: str
    attrs: dict[str, str]
    depth: int


def _parse_manifest(data: bytes) -> _Manifest:
    if data[:2] == b"<?" or data.lstrip()[:1] == b"<":
        raise ApkError("plain-text manifest: not a built Android app")
    elements = parse_axml(data)
    m = _Manifest()
    component: _Element | None = None
    for el in elements:
        if component is not None and el.depth <= component.depth:
            component = None
        if el.name == "manifest":
            m.package = el.attrs.get("package", "")
            m.version_name = el.attrs.get("versionName")
        elif el.name == "application":
            label = el.attrs.get("label")
            if label and not label.startswith("@"):
                m.label = label
        elif el.name.startswith("uses-permission"):
            if perm := el.attrs.get("name"):
                m.permissions.add(perm)
        elif el.name in ("service", "receiver", "activity"):
            component = el
            perm = el.attrs.get("permission")
            cname = el.attrs.get("name", "?")
            if perm == _ACCESSIBILITY:
                m.accessibility.append(cname)
            elif perm == _DEVICE_ADMIN:
                m.device_admin.append(cname)
            elif perm == _NOTIFICATION_LISTENER:
                m.notification_listeners.append(cname)
        elif (
            el.name == "action"
            and component is not None
            and component.name == "receiver"
            and el.attrs.get("name") in _SMS_ACTIONS
        ):
            cname = component.attrs.get("name", "?")
            if cname not in m.sms_receivers:
                m.sms_receivers.append(cname)
    if not m.package:
        raise ApkError("manifest has no package name")
    return m


def parse_axml(data: bytes) -> list[_Element]:
    """Return start elements in document order. Raises ApkError on anything malformed."""
    try:
        return _parse_axml(data)
    except (struct.error, IndexError, UnicodeDecodeError, ValueError) as exc:
        raise ApkError(f"malformed binary XML: {exc}") from exc


def _parse_axml(data: bytes) -> list[_Element]:
    if len(data) < 8:
        raise ApkError("manifest too short")
    xml_type, header_size, total = struct.unpack_from("<HHI", data, 0)
    if xml_type != _RES_XML or header_size < 8:
        raise ApkError("manifest is not binary XML")
    end = min(total, len(data))
    strings: list[str] = []
    resource_ids: list[int] = []
    elements: list[_Element] = []
    depth = 0
    pos = header_size
    while pos + 8 <= end:
        ctype, chead, csize = struct.unpack_from("<HHI", data, pos)
        if csize < 8 or pos + csize > end or chead > csize:
            raise ApkError("corrupt chunk size")
        if ctype == _RES_STRING_POOL:
            strings = _string_pool(data, pos, chead, csize)
        elif ctype == _RES_XML_RESOURCE_MAP:
            count = (csize - chead) // 4
            resource_ids = list(struct.unpack_from(f"<{count}I", data, pos + chead))
        elif ctype == _RES_XML_START_ELEMENT:
            elements.append(_start_element(data, pos, chead, strings, resource_ids, depth))
            depth += 1
        elif ctype == _RES_XML_END_ELEMENT:
            depth = max(0, depth - 1)
        pos += csize
    if not elements:
        raise ApkError("manifest has no elements")
    return elements


def _string_pool(data: bytes, pos: int, head: int, size: int) -> list[str]:
    count, _styles, flags, strings_start, _styles_start = struct.unpack_from("<IIIII", data, pos + 8)
    if count > 200_000:
        raise ApkError("string pool too large")
    offsets = struct.unpack_from(f"<{count}I", data, pos + head)
    base = pos + strings_start
    limit = pos + size
    utf8 = bool(flags & _UTF8_FLAG)
    out = []
    for off in offsets:
        p = base + off
        if p >= limit:
            raise ApkError("string offset out of range")
        out.append(_utf8_string(data, p, limit) if utf8 else _utf16_string(data, p, limit))
    return out


def _utf8_string(data: bytes, p: int, limit: int) -> str:
    def length(at: int) -> tuple[int, int]:
        first = data[at]
        if first & 0x80:
            return ((first & 0x7F) << 8) | data[at + 1], 2
        return first, 1

    _chars, n1 = length(p)
    nbytes, n2 = length(p + n1)
    start = p + n1 + n2
    if start + nbytes > limit:
        raise ApkError("string runs past its pool")
    return data[start : start + nbytes].decode("utf-8", "replace")


def _utf16_string(data: bytes, p: int, limit: int) -> str:
    (n,) = struct.unpack_from("<H", data, p)
    p += 2
    if n & 0x8000:
        (low,) = struct.unpack_from("<H", data, p)
        n = ((n & 0x7FFF) << 16) | low
        p += 2
    if p + 2 * n > limit:
        raise ApkError("string runs past its pool")
    return data[p : p + 2 * n].decode("utf-16-le", "replace")


def _start_element(
    data: bytes, pos: int, head: int, strings: list[str], resource_ids: list[int], depth: int
) -> _Element:
    def s(idx: int) -> str:
        return strings[idx] if idx != _NO_INDEX and idx < len(strings) else ""

    _ns, name_idx, attr_start, attr_size, attr_count = struct.unpack_from("<IIHHH", data, pos + head)
    if attr_size < 20 or attr_count > 1000:
        raise ApkError("corrupt attribute table")
    attrs: dict[str, str] = {}
    base = pos + head + attr_start
    for i in range(attr_count):
        a_ns, a_name, a_raw, _vsize, _res0, a_type, a_data = struct.unpack_from(
            "<IIIHBBI", data, base + i * attr_size
        )
        name = s(a_name)
        if a_name < len(resource_ids) and resource_ids[a_name] in _ATTR_BY_RESOURCE_ID:
            name = _ATTR_BY_RESOURCE_ID[resource_ids[a_name]]
        if not name:
            continue
        if a_raw != _NO_INDEX:
            value = s(a_raw)
        elif a_type == _TYPE_STRING:
            value = s(a_data)
        elif a_type == 0x01:  # reference
            value = f"@0x{a_data:08x}"
        else:
            value = str(a_data)
        if a_ns == _NO_INDEX or s(a_ns) in ("", ANDROID_NS) or name not in attrs:
            attrs[name] = value
    return _Element(name=s(name_idx), attrs=attrs, depth=depth)


class ApkReader:
    """The AppReader port for Android files."""

    def __init__(self, limits: ApkLimits | None = None) -> None:
        self.limits = limits or ApkLimits()

    def is_app(self, data: bytes) -> bool:
        return is_apk(data)

    def read(self, data: bytes) -> ApkInfo:
        return read_apk(data, self.limits)
