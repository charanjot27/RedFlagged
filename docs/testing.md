# Final testing

Move on only when each test passes. Numbers marked *limit* are starting points: agree your own
before launch and write them down here.

## 1. Automatic tests

```bash
pytest -q
```

GitHub runs the same tests, lint, type checks, secret scan, dependency scan, template check and
sandbox image scan on every pull request (`.github/workflows/ci.yml`).

## 2. Sample sets (accuracy)

Build a CSV per release with fresh, real samples: several hundred per main type, each labelled by
two people (keep only rows they agree on). Columns:

| Column | Meaning |
|---|---|
| `what` | `text`, `link` or `file` |
| `value` | the text, the link, or a file path relative to the CSV |
| `label` | `bad` (scam or fake) or `genuine` |
| `language` | `en`, `hi`, `pa` or `hinglish` |
| `group` | optional: what to report it under, e.g. `kyc`, `job`, `apk` |
| `kind`, `caption`, `purpose` | optional, as for `redflagged check` |

```bash
redflagged evaluate samples.csv --max-miss 0.05 --max-false-alarm 0.02
```

It prints, per group and language: how many bad items were caught (Danger), how many were missed
outright ("Nothing bad found" — the worst result), how many genuine items got a false Danger, and how
many answers were "Not sure". It exits with an error when a group breaks a limit or a sample could
not be checked. A starter set (made-up, for smoke testing only) is in `tests/samples/eval/`.

Run links against staging, not your laptop: pages change, and the sandbox should be the real one.
Block a release if any language gets worse than the last release.

## 3. Training data for MuRIL

Collected messages contain people's details. Before anyone labels them:

```bash
redflagged prepare-data collected.csv cleaned.csv
```

This replaces phone numbers, e-mail and UPI addresses, card/Aadhaar/account numbers, codes and
links with placeholders, and drops exact duplicates. It cannot find names: a person reads every row.
Then follow `models/data/README.md` and `models/muril/train.py`.

## 4. Photo collection

Add fact-checked photos (from IFCN fact-checkers such as Alt News, BOOM, PIB Fact Check) from a CSV
with columns `file,date,place,source[,caption,rating]`:

```bash
redflagged index-photos photos.csv
```

## 5. Failure drills (on staging)

| Switch off | Expected answer |
|---|---|
| Bedrock (wrong model id) | ready-written reply, verdict unchanged |
| Fact-check key | news answers "We could not check this news" |
| Sandbox (stop the ECS service / wrong image) | "We could not open this. Please don't open it yet." |
| SageMaker endpoint | rules still run; at best "Not sure" |

A failure must never produce "Nothing bad found".

## 6. Sandbox safety (on staging)

Submit test pages that try to reach `169.254.169.254`, `10.x`/`172.16.x`/`192.168.x` addresses,
`localhost`, and a redirect into each. All must appear in `blocked_requests` and nothing may reach
your AWS account. Repeat after every sandbox change.

## 7. Load

```bash
export TELEGRAM_WEBHOOK_SECRET=...   # staging value
python scripts/load_test.py --url "<WebhookUrl>" --chat-id <your chat id> -n 500 -c 50
```

Pass: every update accepted, the queue drains to 0, the dead-letter queue stays empty.

## 8. Speed (section 11 targets)

Known item under 2 s, message under 5 s, link under 60 s, call warning under 3 s after a sentence
ends. Read them from the CloudWatch dashboards / logs on staging.

## 9. People

Five relatives use the bot for a week without help. Note every answer they did not understand and
fix the wording before the trial.
