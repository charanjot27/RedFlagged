"""Builds tiny, harmless APK-shaped zip files for tests: a binary-XML manifest and nothing that runs."""

from __future__ import annotations

import io
import struct
import zipfile
from dataclasses import dataclass, field

ANDROID_NS = "http://schemas.android.com/apk/res/android"
_RESOURCE_IDS = {"label": 0x01010001, "name": 0x01010003, "permission": 0x01010006}


@dataclass
class El:
    name: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[El] = field(default_factory=list)


def manifest(
    package: str,
    permissions: list[str] = (),  # type: ignore[assignment]
    label: str | None = None,
    services: list[tuple[str, str]] = (),  # type: ignore[assignment]  # (name, permission)
    sms_receiver: str | None = None,
) -> El:
    app = El("application", {"label": label} if label else {})
    for name, perm in services:
        app.children.append(El("service", {"name": name, "permission": perm}))
    if sms_receiver:
        action = El("action", {"name": "android.provider.Telephony.SMS_RECEIVED"})
        app.children.append(El("receiver", {"name": sms_receiver}, [El("intent-filter", {}, [action])]))
    root = El("manifest", {"package": package})
    root.children = [El("uses-permission", {"name": p}) for p in permissions] + [app]
    return root


def encode_axml(root: El) -> bytes:
    # Attribute names with resource ids must come first in the pool (index == resource map index).
    strings: list[str] = list(_RESOURCE_IDS)

    def idx(s: str) -> int:
        if s not in strings:
            strings.append(s)
        return strings.index(s)

    def walk(el: El) -> None:
        idx(el.name)
        for k, v in el.attrs.items():
            idx(k)
            idx(v)
        for c in el.children:
            walk(c)

    ns_idx = idx(ANDROID_NS)
    walk(root)

    body = bytearray()

    def emit(el: El) -> None:
        attrs = b""
        for k, v in el.attrs.items():
            ns = ns_idx if k in _RESOURCE_IDS else 0xFFFFFFFF
            attrs += struct.pack("<IIIHBBI", ns, idx(k), idx(v), 8, 0, 0x03, idx(v))
        start = struct.pack("<II", 1, 0xFFFFFFFF) + struct.pack(
            "<IIHHHHHH", 0xFFFFFFFF, idx(el.name), 20, 20, len(el.attrs), 0, 0, 0
        )
        chunk = start + attrs
        body.extend(struct.pack("<HHI", 0x0102, 16, 8 + len(chunk)) + chunk)
        for c in el.children:
            emit(c)
        end = struct.pack("<II", 1, 0xFFFFFFFF) + struct.pack("<II", 0xFFFFFFFF, idx(el.name))
        body.extend(struct.pack("<HHI", 0x0103, 16, 8 + len(end)) + end)

    emit(root)

    encoded = b""
    offsets = []
    for s in strings:
        offsets.append(len(encoded))
        raw = s.encode("utf-16-le")
        encoded += struct.pack("<H", len(s)) + raw + b"\x00\x00"
    while len(encoded) % 4:
        encoded += b"\x00"
    head = 28
    strings_start = head + 4 * len(strings)
    pool = struct.pack("<IIIII", len(strings), 0, 0, strings_start, 0) + struct.pack(
        f"<{len(strings)}I", *offsets
    )
    pool_chunk = struct.pack("<HHI", 0x0001, head, head + len(pool) - 20 + len(encoded)) + pool + encoded
    resmap = struct.pack(f"<{len(_RESOURCE_IDS)}I", *_RESOURCE_IDS.values())
    resmap_chunk = struct.pack("<HHI", 0x0180, 8, 8 + len(resmap)) + resmap
    payload = pool_chunk + resmap_chunk + bytes(body)
    return struct.pack("<HHI", 0x0003, 8, 8 + len(payload)) + payload


def build_apk(root: El, extra: dict[str, bytes] | None = None, cert: bytes | None = b"fake cert") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("AndroidManifest.xml", encode_axml(root))
        zf.writestr(
            "classes.dex", b"dex\n035\x00" + b"\x00" * 32 + b"https://collect.example.invalid/sms\x00"
        )
        if cert is not None:
            zf.writestr("META-INF/CERT.RSA", cert)
        for name, data in (extra or {}).items():
            zf.writestr(name, data)
    return buf.getvalue()
