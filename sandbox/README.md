# Sandbox: the throwaway computer

Everything here runs **untrusted** content. It is deliberately separate from the `redflagged`
package: the image holds no Red Flagged code beyond these scripts, no AWS role, no keys and no
user data.

| File | Does |
| --- | --- |
| `taste_link.py` | Opens a link in a phone-sized Chromium, types fresh fake details, presses the main button (up to 3 steps), records video, logs every request, and lists any request that carries the bait |
| `taste_tool.py` | AI tool / skill / MCP server check (component 9) |
| `proxy/logging_proxy.py` | Egress proxy: checks every host resolves only to public addresses, connects to the checked address (no DNS rebinding), logs one JSON line per connection, caps bytes, time and connections |
| `entrypoint.py` | Fargate start file: reads the task from `TASK_JSON` / `TASK_URL`, runs `taste_<kind>.py`, uploads `report.json` and the video to one-time HTTPS addresses |
| `Dockerfile` | Playwright Chromium + ffmpeg + strace + Node, non-root user |

## Report, not verdict

`taste_link.py` writes observations only (`report.json`, schema `link-report/1`):
`final_url`, `title`, `text_excerpt`, `forms` (what each step asked for: `otp`, `card`,
`password`, `aadhaar`, `phone` …), `requests`, `bait_leaks` (`{field, host, url}`),
`blocked_requests`, `steps`, `error`, `duration_ms`, `video`.
`redflagged.application.checks.link.LinkCheck.judge()` turns that into evidence.

## Bait

Made fresh each run, never a real person's detail: card numbers in the `400000` test range,
phone numbers starting with 5 (no Indian mobile does), Aadhaar-like numbers that fail the Verhoeff
check, `@example.com` e-mail. Short PINs and CVVs are typed but not used as leak proof: a
3-4 digit number appears in ordinary traffic by chance.

## Address safety, in layers

1. `redflagged.adapters.netguard.check_url` before the task starts.
2. Inside the browser, every request and every redirect hop is resolved and refused unless all
   addresses are public (navigation redirects are re-issued as fresh navigations so each hop
   comes back through the check).
3. The egress proxy re-checks and connects to the address it checked.
4. **Production:** run the proxy as a separate egress service (its own task and security group)
   and give the sandbox's security group egress *only* to that proxy, in the separate sandbox
   AWS account. A proxy inside the same task shares its network namespace and is a logging aid,
   not a wall.

## Run locally

```bash
python sandbox/taste_link.py --task task.json --out /tmp/out
```

`task.json`: `{"kind": "link", "job_id": "job_1", "timeout_seconds": 90,
"inputs": {"url": "https://example.com", "bait": true, "max_steps": 3}}`. Set
`PLAYWRIGHT_CHROMIUM_PATH` to use a specific Chromium. `allow_private_hosts` exists for tests
only; production tasks never set it.

```bash
docker build -f sandbox/Dockerfile -t redflagged-sandbox .
```
