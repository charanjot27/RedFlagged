"""A guard session: a project copy with fake secrets, and the private map to put real ones back.

The map of real secrets lives in ``~/.redflagged/guard/<id>/map.json`` (0600), never in the copy,
so the agent working in the copy cannot read it.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import secrets
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from redflagged.guard.detect import iter_files, make_fake, read_text, scan_path
from redflagged.guard.policy import Policy, load_policy

_ID_RE = re.compile(r"^[a-z0-9]{12}$")
_TEST_RE = re.compile(r"(^|/)(tests?|spec|__tests__)(/|$)|(_test|\.test|\.spec|test_)[^/]*$", re.IGNORECASE)


class GuardError(Exception):
    pass


def guard_home() -> Path:
    return Path(os.environ.get("REDFLAGGED_GUARD_HOME") or Path.home() / ".redflagged" / "guard")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_private(path: Path, data: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(data)
    os.chmod(path, 0o600)


@dataclass
class Session:
    session_id: str
    source: str
    copy: str
    created_at: float
    policy: str | None = None
    hashes: dict[str, str] = field(default_factory=dict)  # rel -> sha256 of the source at prepare time
    placements: dict[str, list[str]] = field(default_factory=dict)  # rel -> fakes placed in that file
    skipped: list[str] = field(default_factory=list)

    @property
    def directory(self) -> Path:
        return guard_home() / self.session_id

    def save(self, secret_map: dict[str, str] | None = None) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        os.chmod(self.directory, 0o700)
        _write_private(self.directory / "session.json", json.dumps(asdict(self), indent=2))
        if secret_map is not None:
            _write_private(self.directory / "map.json", json.dumps(secret_map, indent=2))

    @classmethod
    def load(cls, session_id: str) -> Session:
        if not _ID_RE.match(session_id):
            raise GuardError(f"not a session id: {session_id!r}")
        path = guard_home() / session_id / "session.json"
        if not path.exists():
            raise GuardError(f"no session {session_id}")
        return cls(**json.loads(path.read_text()))

    def secret_map(self) -> dict[str, str]:
        """real -> fake"""
        return dict(json.loads((self.directory / "map.json").read_text()))


def _to_fakes(text: str, secret_map: dict[str, str]) -> tuple[str, list[str]]:
    placed = []
    for real in sorted(secret_map, key=len, reverse=True):
        if real in text:
            text = text.replace(real, secret_map[real])
            placed.append(secret_map[real])
    return text, placed


def prepare(source: Path, out: Path, policy_path: str | None = None) -> Session:
    source = source.resolve()
    out = out.resolve()
    if not source.is_dir():
        raise GuardError(f"{source} is not a folder")
    if out == source or source in out.parents:
        raise GuardError("the copy must be outside the project folder")
    if out.exists() and any(out.iterdir()):
        raise GuardError(f"{out} is not empty")
    policy: Policy = load_policy(policy_path)

    findings = scan_path(source)
    secret_map: dict[str, str] = {}
    for f in findings:
        if f.secret not in secret_map:
            secret_map[f.secret] = make_fake(f.secret, set(secret_map.values()))

    session = Session(
        session_id=secrets.token_hex(6),
        source=str(source),
        copy=str(out),
        created_at=time.time(),
        policy=str(Path(policy_path).resolve()) if policy_path else None,
    )
    out.mkdir(parents=True, exist_ok=True)
    for path in iter_files(source):
        rel = path.relative_to(source).as_posix()
        if not policy.allows_path(rel):
            session.skipped.append(rel)
            continue
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        text = read_text(path)
        if text is None:
            shutil.copy2(path, dest)
        else:
            faked, placed = _to_fakes(text, secret_map)
            dest.write_bytes(faked.encode("utf-8", "surrogateescape"))
            shutil.copystat(path, dest)
            if placed:
                session.placements[rel] = placed
        session.hashes[rel] = _sha(path)
    session.save(secret_map)
    return session


@dataclass
class Review:
    changed: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)  # source changed since prepare
    warnings: list[str] = field(default_factory=list)
    diff: str = ""


def _copy_files(copy: Path) -> dict[str, Path]:
    return {p.relative_to(copy).as_posix(): p for p in iter_files(copy)}


def review(session: Session) -> Review:
    source, copy = Path(session.source), Path(session.copy)
    secret_map = session.secret_map()
    fakes = set(secret_map.values())
    result = Review()
    current = _copy_files(copy)
    diffs: list[str] = []

    for dirpath, _dirs, files in os.walk(copy, followlinks=False):
        for name in files:
            p = Path(dirpath) / name
            if p.is_symlink():
                result.warnings.append(
                    f"{p.relative_to(copy).as_posix()}: the agent created a link; it will not be copied back"
                )

    for rel, path in sorted(current.items()):
        src = source / rel
        new_text = read_text(path)
        if rel in session.hashes:
            if not src.exists() or _sha(src) != session.hashes[rel]:
                result.conflicts.append(rel)
            old_text = read_text(src) if src.exists() else None
            expected = _to_fakes(old_text, secret_map)[0] if old_text is not None else None
            if new_text is not None and expected is not None:
                if new_text == expected:
                    continue
                diffs += difflib.unified_diff(
                    expected.splitlines(keepends=True),
                    new_text.splitlines(keepends=True),
                    f"a/{rel}",
                    f"b/{rel}",
                )
            elif src.exists() and path.read_bytes() == src.read_bytes():
                continue
            result.changed.append(rel)
        else:
            result.added.append(rel)
            if new_text is not None:
                diffs += difflib.unified_diff([], new_text.splitlines(keepends=True), "/dev/null", f"b/{rel}")
        if new_text is not None:
            allowed = set(session.placements.get(rel, []))
            for fake in fakes:
                if fake in new_text and (
                    fake not in allowed or new_text.count(fake) > _expected_count(src, fake, secret_map)
                ):
                    result.warnings.append(
                        f"{rel}: the agent copied a secret here; it will stay fake in this file"
                    )
                    break

    for rel in sorted(session.hashes):
        if rel not in current:
            result.deleted.append(rel)
            if _TEST_RE.search(rel):
                result.warnings.append(f"{rel}: the agent deleted a test file")
    result.diff = "".join(diffs)
    return result


def _expected_count(src: Path, fake: str, secret_map: dict[str, str]) -> int:
    text = read_text(src) if src.exists() else None
    real = next((r for r, f in secret_map.items() if f == fake), None)
    return text.count(real) if text is not None and real else 0


@dataclass
class ApplyResult:
    written: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def apply(session: Session, plan: Review) -> ApplyResult:
    """Copy the agent's changes back. Real secrets return only to the files they came from."""
    source, copy = Path(session.source).resolve(), Path(session.copy).resolve()
    back = {fake: real for real, fake in session.secret_map().items()}
    out = ApplyResult()
    for rel in plan.changed + plan.added:
        src_path, dest = copy / rel, (source / rel).resolve()
        if rel in plan.conflicts or source not in dest.parents or src_path.is_symlink():
            out.skipped.append(rel)
            continue
        data = src_path.read_bytes()
        text = read_text(src_path)
        if text is not None:
            for fake in session.placements.get(rel, []):
                if fake in back:
                    text = text.replace(fake, back[fake])
            data = text.encode("utf-8", "surrogateescape")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        out.written.append(rel)
    for rel in plan.deleted:
        dest = (source / rel).resolve()
        if rel in plan.conflicts or source not in dest.parents:
            out.skipped.append(rel)
            continue
        if dest.exists() and _sha(dest) == session.hashes.get(rel):
            dest.unlink()
            out.removed.append(rel)
        else:
            out.skipped.append(rel)
    return out
