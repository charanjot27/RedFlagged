"""Checks that a deployed Red Flagged works end to end, and says so in plain words.

    python scripts/smoke_test.py --api https://abc123.execute-api.ap-south-1.amazonaws.com
    python scripts/smoke_test.py --api http://127.0.0.1:8080          # your own computer

Steps: service status, device sign-up, a scam text (must not be "Nothing bad found"), an ordinary text,
and a link opened in the throwaway browser. Exit code 0 when everything passed.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

SCAM = "URGENT: your SBI account will be blocked today. Share the OTP you received now to keep it open."
NORMAL = "Meeting moved to 4 pm tomorrow, see you at the office."


class Api:
    def __init__(self, base: str, timeout: float = 20) -> None:
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.key = ""

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["X-Api-Key"] = self.key
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310 - the operator's own API
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"null")

    def check(self, body: dict[str, Any], wait: float) -> dict[str, Any]:
        status, sub = self.request("POST", "/v1/checks", body)
        if status not in (200, 202):
            raise RuntimeError(f"sending failed ({status}): {sub}")
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            status, result = self.request("GET", f"/v1/checks/{sub['job_id']}?language=en")
            if status == 200 and result.get("status") == "DONE":
                return dict(result)
            time.sleep(2)
        raise RuntimeError("the check did not finish in time")


def run(api: Api, link_url: str, skip_link: bool) -> list[tuple[str, bool, str]]:
    results: list[tuple[str, bool, str]] = []

    def step(name: str, fn: Callable[[], str]) -> None:
        try:
            results.append((name, True, fn()))
        except Exception as exc:
            results.append((name, False, str(exc)))

    def health() -> str:
        status, body = api.request("GET", "/v1/health")
        if status != 200 or body.get("status") != "ok":
            raise RuntimeError(f"status {status}: {body}")
        off = [k for k, v in body["checks"].items() if v != "ok"]
        return "working" + (f" (not set up: {', '.join(off)})" if off else "")

    def device() -> str:
        status, body = api.request("POST", "/v1/devices")
        if status != 201:
            raise RuntimeError(f"status {status}: {body}")
        api.key = body["api_key"]
        return "signed up"

    def scam() -> str:
        result = api.check({"type": "text", "text": SCAM}, wait=60)
        verdict = result["outcome"]["verdict"]
        if verdict == "NOTHING_BAD_FOUND":
            raise RuntimeError("a clear scam was answered 'Nothing bad found'")
        return verdict

    def normal() -> str:
        return str(api.check({"type": "text", "text": NORMAL}, wait=60)["outcome"]["verdict"])

    def link() -> str:
        result = api.check({"type": "link", "url": link_url}, wait=180)
        failed = result["outcome"].get("failed_checks") or []
        if "link" in failed:
            raise RuntimeError("the throwaway browser could not open the link")
        return str(result["outcome"]["verdict"]) + (
            " (with recording)" if result.get("media", {}).get("video") else ""
        )

    step("Service status", health)
    step("Device sign-up", device)
    if api.key:
        step("Scam message is flagged", scam)
        step("Ordinary message", normal)
        if not skip_link:
            step("Link opened in the throwaway browser", link)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--api", required=True, help="the API address, without /v1")
    parser.add_argument("--link", default="https://example.com/", help="a harmless link to open")
    parser.add_argument("--skip-link", action="store_true", help="skip the throwaway-browser test")
    args = parser.parse_args(argv)
    if not args.api.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        print("Use an https:// address (or http://127.0.0.1 for your own computer).", file=sys.stderr)
        return 2
    results = run(Api(args.api), args.link, args.skip_link)
    for name, passed, detail in results:
        print(f"{'✅' if passed else '❌'} {name}: {detail}")
    failed = [r for r in results if not r[1]]
    print("All checks passed." if not failed else f"{len(failed)} check(s) failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
