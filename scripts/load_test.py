"""Load test for the Telegram webhook (section 12: "a sudden rush is queued, not lost").

Sends N fake Telegram updates to a deployed webhook, with the webhook secret header, from many
threads at once, and reports how many were accepted and how fast. Use the STAGING stack and your
own Telegram chat id: the bot will answer each one (expect many messages, or rate-limit replies).

    python scripts/load_test.py --url https://.../telegram/webhook --chat-id 123456 -n 500 -c 50

Then confirm in AWS that nothing was lost: the SQS queue drains to 0 and the dead-letter queue
stays empty (CloudWatch alarm "DeadLetters"). The webhook secret is read from the
TELEGRAM_WEBHOOK_SECRET environment variable, never from the command line.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor


def fake_update(update_id: int, chat_id: int) -> dict[str, object]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "date": int(time.time()),
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": chat_id, "is_bot": False, "first_name": "Load test"},
            "text": f"load test {update_id}: please check this message",
        },
    }


def send(url: str, secret: str, body: bytes, timeout: float) -> tuple[int, float]:
    request = urllib.request.Request(  # noqa: S310 - the URL is the operator's own webhook
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "X-Telegram-Bot-Api-Secret-Token": secret},
    )
    start = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            status = response.status
    except urllib.error.HTTPError as exc:
        status = exc.code
    except (urllib.error.URLError, TimeoutError):
        status = 0
    return status, time.monotonic() - start


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", required=True, help="the WebhookUrl output of the staging stack")
    p.add_argument("--chat-id", type=int, required=True, help="your own Telegram chat id")
    p.add_argument("-n", "--requests", type=int, default=200)
    p.add_argument("-c", "--concurrency", type=int, default=20)
    p.add_argument("--timeout", type=float, default=10)
    args = p.parse_args(argv)

    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    if not secret:
        print("Set TELEGRAM_WEBHOOK_SECRET (the same value as in the stack's secret).", file=sys.stderr)
        return 2
    if not args.url.startswith("https://"):
        print("The webhook URL must start with https://", file=sys.stderr)
        return 2

    first_id = random.randint(10**9, 2 * 10**9)  # far from real update ids
    bodies = [json.dumps(fake_update(first_id + i, args.chat_id)).encode() for i in range(args.requests)]
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        results = list(pool.map(lambda b: send(args.url, secret, b, args.timeout), bodies))
    elapsed = time.monotonic() - started

    statuses = Counter(status for status, _ in results)
    latencies = sorted(t for _, t in results)
    p95 = latencies[int(len(latencies) * 0.95) - 1] if latencies else 0.0
    print(f"Sent {len(results)} updates in {elapsed:.1f}s ({len(results) / elapsed:.0f}/s)")
    print("Status codes: " + ", ".join(f"{code or 'no answer'}: {n}" for code, n in sorted(statuses.items())))
    print(f"Latency: median {statistics.median(latencies) * 1000:.0f} ms, 95th {p95 * 1000:.0f} ms")
    accepted = statuses.get(200, 0)
    if accepted != len(results):
        print(f"FAIL: {len(results) - accepted} updates were not accepted.", file=sys.stderr)
        return 1
    print("All accepted. Now check that the queue drains and the dead-letter queue stays empty.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
