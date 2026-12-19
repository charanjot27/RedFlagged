"""Runs at every Python start-up via redflagged_shield.pth (installed with the package). It costs
almost nothing unless REDFLAGGED_SHIELD is set: then Shield turns on before the app's own code runs."""

import os

if os.environ.get("REDFLAGGED_SHIELD", "").strip().lower() not in ("", "0", "off", "false", "no"):
    try:
        import redflagged_shield

        redflagged_shield.protect_from_env()
    except Exception as exc:  # never stop a program from starting
        import sys

        print(f"Red Flagged Shield could not start: {exc}", file=sys.stderr)
