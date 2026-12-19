"""docs/openapi.yaml is valid, covers every route, and web/openapi.json matches it."""

import re
from pathlib import Path

import pytest
import yaml

from redflagged.entrypoints import local_server

ROOT = Path(__file__).resolve().parents[2]
SPEC = yaml.safe_load((ROOT / "docs" / "openapi.yaml").read_text(encoding="utf-8"))


def test_spec_is_valid_openapi_31():
    validator = pytest.importorskip("openapi_spec_validator")
    validator.validate(SPEC)
    assert SPEC["openapi"].startswith("3.1")


def spec_routes():
    return {f"{method.upper()} {path}" for path, ops in SPEC["paths"].items() for method in ops}


def test_every_local_server_route_is_documented():
    served = {route for _method, _pattern, route in local_server._ROUTES}
    assert served <= spec_routes(), served - spec_routes()


def test_every_api_route_is_documented():
    source = (ROOT / "src" / "redflagged" / "entrypoints" / "api.py").read_text(encoding="utf-8")
    handled = set(re.findall(r'route == "([A-Z]+ /v1/[^"]+)"', source))
    assert handled and handled <= spec_routes(), handled - spec_routes()


def test_web_copy_is_up_to_date():
    from scripts.build_api_docs import render

    assert (ROOT / "web" / "openapi.json").read_text(encoding="utf-8") == render(), (
        "run: python scripts/build_api_docs.py"
    )
