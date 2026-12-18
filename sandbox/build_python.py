"""Build a Python package the way an installer would, so its build code runs under strace.

Calls the package's own PEP 517 build backend (``setup.py`` through setuptools when there is no
``pyproject.toml`` backend). This is what ``pip install --no-build-isolation`` would run, without
needing pip in the sandbox image.

Usage: python build_python.py SOURCE_DIR WHEEL_DIR
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

try:
    from pyproject_hooks import BuildBackendHookCaller, quiet_subprocess_runner
except ImportError:  # developer machines: pip ships the same library
    from pip._vendor.pyproject_hooks import (  # type: ignore[no-redef]
        BuildBackendHookCaller,
        quiet_subprocess_runner,
    )

LEGACY_BACKEND = "setuptools.build_meta:__legacy__"


def backend_for(source: Path) -> tuple[str, list[str] | None]:
    pyproject = source / "pyproject.toml"
    if not pyproject.is_file():
        return LEGACY_BACKEND, None
    system = tomllib.loads(pyproject.read_text(encoding="utf-8", errors="replace")).get("build-system", {})
    backend = system.get("build-backend") or LEGACY_BACKEND
    paths = system.get("backend-path")
    return str(backend), [str(p) for p in paths] if isinstance(paths, list) else None


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    source, out = Path(argv[0]).resolve(), Path(argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    backend, backend_path = backend_for(source)
    caller = BuildBackendHookCaller(
        str(source), backend, backend_path=backend_path, runner=quiet_subprocess_runner
    )
    wheel = caller.build_wheel(str(out))
    print(wheel)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
