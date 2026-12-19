"""Loaded by ``redflagged-shield run``: turns Shield on before the program's own code runs."""

import importlib.util
import os
import sys

try:
    import redflagged_shield

    redflagged_shield.protect_from_env()
except Exception as exc:  # never stop a program from starting
    print(f"Red Flagged Shield could not start: {exc}", file=sys.stderr)

# If the program has its own sitecustomize further down the path, still run it.
_here = os.path.dirname(os.path.abspath(__file__))
for _entry in sys.path:
    if os.path.abspath(_entry or ".") == _here:
        continue
    _candidate = os.path.join(_entry or ".", "sitecustomize.py")
    if os.path.isfile(_candidate):
        _spec = importlib.util.spec_from_file_location("_user_sitecustomize", _candidate)
        if _spec and _spec.loader:
            _spec.loader.exec_module(importlib.util.module_from_spec(_spec))
        break
