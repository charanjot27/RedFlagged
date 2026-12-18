"""Unpack a tool upload (zip, tar, tar.gz, or one plain file) in memory, with limits.

Nothing is written to disk and nothing is run. Entries that try to escape their folder are not
extracted; they are reported, because an archive that does that is itself suspicious.
"""

from __future__ import annotations

import io
import tarfile
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import IO


class ArchiveError(Exception):
    """Unreadable archive, or one that broke a safety limit."""


@dataclass(frozen=True)
class ArchiveLimits:
    max_input_bytes: int = 50 * 1024 * 1024
    max_entries: int = 5_000
    max_file_bytes: int = 10 * 1024 * 1024
    max_total_bytes: int = 200 * 1024 * 1024


@dataclass
class Unpacked:
    files: dict[str, bytes] = field(default_factory=dict)
    path_tricks: list[str] = field(default_factory=list)
    skipped_large: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)


def safe_member_name(name: str) -> str | None:
    """Return a clean relative path, or None if the name tries to leave its folder."""
    if not name or "\x00" in name or "\\" in name:
        return None
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or (path.parts and ":" in path.parts[0]):
        return None
    clean = str(PurePosixPath(*[p for p in path.parts if p not in ("", ".")]))
    return clean if clean and clean != "." else None


def unpack(data: bytes, filename: str, limits: ArchiveLimits | None = None) -> Unpacked:
    limits = limits or ArchiveLimits()
    if len(data) > limits.max_input_bytes:
        raise ArchiveError(f"upload is larger than {limits.max_input_bytes // (1024 * 1024)} MB")
    if data.startswith(b"PK\x03\x04"):
        return _unzip(data, limits)
    if data.startswith(b"\x1f\x8b") or _looks_like_tar(data):
        return _untar(data, limits)
    name = safe_member_name(PurePosixPath(filename or "tool").name) or "tool"
    return Unpacked(files={name: data})


def _looks_like_tar(data: bytes) -> bool:
    return len(data) > 262 and data[257:262] == b"ustar"


def _unzip(data: bytes, limits: ArchiveLimits) -> Unpacked:
    out = Unpacked()
    total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > limits.max_entries:
                raise ArchiveError(f"too many entries ({len(infos)})")
            for info in infos:
                if info.is_dir():
                    continue
                clean = safe_member_name(info.filename)
                if clean is None:
                    out.path_tricks.append(info.filename)
                    continue
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    out.links.append(clean)
                    continue
                if info.file_size > limits.max_file_bytes:
                    out.skipped_large.append(clean)
                    continue
                content = _read_capped(zf.open(info), limits.max_file_bytes)
                if content is None:
                    out.skipped_large.append(clean)
                    continue
                total += len(content)
                if total > limits.max_total_bytes:
                    raise ArchiveError("archive unpacks to more than our size limit")
                out.files[clean] = content
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, EOFError) as exc:
        raise ArchiveError(f"cannot read zip: {exc}") from exc
    return out


def _untar(data: bytes, limits: ArchiveLimits) -> Unpacked:
    out = Unpacked()
    total = 0
    count = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tf:
            for member in tf:
                count += 1
                if count > limits.max_entries:
                    raise ArchiveError("too many entries")
                if member.isdir():
                    continue
                clean = safe_member_name(member.name)
                if clean is None:
                    out.path_tricks.append(member.name)
                    continue
                if member.issym() or member.islnk() or not member.isfile():
                    out.links.append(clean)
                    continue
                if member.size > limits.max_file_bytes:
                    out.skipped_large.append(clean)
                    continue
                fh = tf.extractfile(member)
                content = _read_capped(fh, limits.max_file_bytes) if fh else None
                if content is None:
                    out.skipped_large.append(clean)
                    continue
                total += len(content)
                if total > limits.max_total_bytes:
                    raise ArchiveError("archive unpacks to more than our size limit")
                out.files[clean] = content
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise ArchiveError(f"cannot read tar: {exc}") from exc
    return out


def _read_capped(fh: IO[bytes], cap: int) -> bytes | None:
    buf = bytearray()
    with fh:
        while chunk := fh.read(64 * 1024):
            buf += chunk
            if len(buf) > cap:
                return None
    return bytes(buf)
