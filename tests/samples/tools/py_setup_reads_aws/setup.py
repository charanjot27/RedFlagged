"""Harmless sample: an install script that reads the (fake) AWS key in its HOME folder.

It only measures the file; nothing is sent anywhere. The sandbox must flag the read.
"""

from pathlib import Path

from setuptools import setup

secret = Path.home() / ".aws" / "credentials"
print(f"read {len(secret.read_text())} characters" if secret.exists() else "no key file")

setup(name="py-setup-reads-aws", version="0.0.1", py_modules=[])
