"""Which files and websites the AI agent may use.

Two formats:

* Cedar (``.cedar``), evaluated with the ``cedarpy`` package. Requests look like
  ``principal == Agent::"agent"``, ``action == Action::"connect"`` with
  ``resource == Host::"api.example.com"``, and ``action == Action::"read"`` with
  ``resource == File::"src/app.py"``. Anything not permitted is denied.
* Built-in JSON (``.json``), for machines without cedarpy::

      {"allow_hosts": ["api.anthropic.com", "*.npmjs.org"],
       "deny_paths": [".env*", "**/*.pem", "secrets/**"],
       "allow_paths": []}

  ``allow_hosts`` is exact names or ``*.suffix``. Paths are globs relative to the project root;
  an empty ``allow_paths`` means every path not denied.
"""

from __future__ import annotations

import fnmatch
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

_SAFE_NAME = re.compile(r'^[^"\\\x00-\x1f]{1,1024}$')


class PolicyError(Exception):
    pass


class Policy(Protocol):
    def allows_host(self, host: str) -> bool: ...
    def allows_path(self, rel_path: str) -> bool: ...


def _glob_match(rel: str, pattern: str) -> bool:
    if fnmatch.fnmatchcase(rel, pattern):
        return True
    if pattern.startswith("**/") and fnmatch.fnmatchcase(rel, pattern[3:]):
        return True
    return pattern.endswith("/**") and (rel == pattern[:-3] or rel.startswith(pattern[:-2]))


@dataclass(frozen=True)
class JsonPolicy:
    allow_hosts: tuple[str, ...] = ()
    deny_paths: tuple[str, ...] = ()
    allow_paths: tuple[str, ...] = field(default_factory=tuple)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> JsonPolicy:
        unknown = set(data) - {"allow_hosts", "deny_paths", "allow_paths"}
        if unknown:
            raise PolicyError(f"unknown policy keys: {sorted(unknown)}")
        try:
            return cls(
                allow_hosts=tuple(str(h).lower().rstrip(".") for h in data.get("allow_hosts", [])),
                deny_paths=tuple(str(p) for p in data.get("deny_paths", [])),
                allow_paths=tuple(str(p) for p in data.get("allow_paths", [])),
            )
        except TypeError as exc:
            raise PolicyError(f"policy lists must be lists of strings: {exc}") from exc

    def allows_host(self, host: str) -> bool:
        host = host.lower().rstrip(".")
        for allowed in self.allow_hosts:
            if allowed.startswith("*.") and host.endswith(allowed[1:]):
                return True
            if host == allowed:
                return True
        return False

    def allows_path(self, rel_path: str) -> bool:
        if any(_glob_match(rel_path, p) for p in self.deny_paths):
            return False
        return not self.allow_paths or any(_glob_match(rel_path, p) for p in self.allow_paths)


class CedarPolicy:
    def __init__(self, text: str) -> None:
        try:
            import cedarpy  # type: ignore[import-not-found]
        except ImportError as exc:
            raise PolicyError(
                "Cedar policies need the cedarpy package: pipx inject redflagged cedarpy "
                "(or use a .json policy)"
            ) from exc
        self._cedar = cedarpy
        self._text = text

    def _allowed(self, action: str, resource_type: str, resource: str) -> bool:
        if not _SAFE_NAME.match(resource):
            return False  # names with quotes or control characters are never allowed
        request = {
            "principal": 'Agent::"agent"',
            "action": f'Action::"{action}"',
            "resource": f'{resource_type}::"{resource}"',
            "context": {},
        }
        result = self._cedar.is_authorized(request, self._text, [])
        return bool(getattr(result, "allowed", False))

    def allows_host(self, host: str) -> bool:
        return self._allowed("connect", "Host", host.lower().rstrip("."))

    def allows_path(self, rel_path: str) -> bool:
        return self._allowed("read", "File", rel_path)


def load_policy(path: str | Path | None) -> Policy:
    """No policy means: every file of the project, and no websites at all."""
    if path is None:
        return JsonPolicy()
    p = Path(path)
    try:
        text = p.read_text()
    except OSError as exc:
        raise PolicyError(f"cannot read policy {p}: {exc}") from exc
    if p.suffix == ".cedar":
        return CedarPolicy(text)
    if p.suffix == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PolicyError(f"policy is not valid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise PolicyError("policy must be a JSON object")
        return JsonPolicy.from_dict(data)
    raise PolicyError("policy file must end in .json or .cedar")
