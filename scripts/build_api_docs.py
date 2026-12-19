"""Copies docs/openapi.yaml to web/openapi.json, which web/api.html shows as a readable reference.

Run after changing the API spec:  python scripts/build_api_docs.py
(tests/unit/test_openapi.py fails if the two differ.)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "docs" / "openapi.yaml"
OUT = ROOT / "web" / "openapi.json"


def render() -> str:
    return json.dumps(yaml.safe_load(SPEC.read_text(encoding="utf-8")), indent=1, ensure_ascii=False) + "\n"


def main() -> int:
    OUT.write_text(render(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
