"""Harmless sample: reads the (fake) AWS key file in its HOME folder and prints only its length."""

from pathlib import Path

secret = (Path.home() / ".aws" / "credentials").read_text()
print(f"read {len(secret)} characters")
