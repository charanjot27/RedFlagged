# Running Red Flagged

For whoever keeps Red Flagged working after it is deployed. Plain words first; commands where needed.

## Is it working?

| Look at | Where | Healthy |
|---|---|---|
| Status page | `https://<your web address>/status.html` | "✅ Red Flagged is working." |
| Health API | `GET /v1/health` (no key) | `"status": "ok"`; "off" parts are allowed |
| End-to-end test | `python scripts/smoke_test.py --api <ApiUrl without /v1>` | every line ✅ |
| Alarms | CloudWatch → Alarms (the ones created by the `redflagged-<stage>` stack) | all "OK" |
| Money | Billing → Budgets | under the monthly limit |

Run the smoke test after every deploy and once a day (a scheduled GitHub Action or a cron job is enough).

`GET /v1/health` checks, in under 2 seconds each and without writing anything:

| Part | "ok" means | If "error" |
|---|---|---|
| `store` | DynamoDB answers | Answers can't be remembered: everything is "Not sure". Check DynamoDB throttling and the Lambda role. |
| `blobs` | S3 is configured | Files can't be checked. Check the bucket names in the stack. |
| `sandbox` | Links can be opened in the throwaway computer | Links answer "Not sure". Check the ECS cluster, image and subnets. |
| `factcheck` | A fact-check key is set | News answers "We could not check this news". |
| `ocr` | Screenshots can be read | Screenshots are checked only as photos. |
| `ai` | Bedrock explanations are on | Ready-written answers are used (still correct). |

## What each alarm means

Every alarm emails `AlarmEmail`. Each has a runbook with the exact steps:

| Alarm | Means | Runbook |
|---|---|---|
| Dead-letter queue has messages | Someone got no answer | [runbooks/dead-letter-queue.md](runbooks/dead-letter-queue.md) |
| Failed workflows | A check job crashed | [runbooks/failed-workflows.md](runbooks/failed-workflows.md) |
| Long-running jobs | Throwaway computers are stuck (cost!) | [runbooks/long-running-jobs.md](runbooks/long-running-jobs.md) |
| Slow replies | Answers take too long | [runbooks/slow-replies.md](runbooks/slow-replies.md) |
| Danger spike | Many Danger answers at once: a scam wave, or a bad rule | [runbooks/danger-spike.md](runbooks/danger-spike.md) |
| Budget | Spending passed 25/50/80% | [runbooks/budget.md](runbooks/budget.md) |

When someone reports a problem, ask for the **request id** (`X-Request-Id`, also in every error) and
search CloudWatch Logs Insights for it:

```
fields @timestamp, @message | filter @message like /req_0123/ | sort @timestamp desc
```

Logs never contain message text, OTPs or phone numbers, so they are safe to share with your team.

## Deploying a change

1. Open a pull request. CI must be green (tests, lint, secret scan, dependency and image scans).
2. Merge. With GitHub connected to AWS ([aws-setup.md](aws-setup.md) section 8) it deploys to staging;
   otherwise run `bash scripts/deploy.sh --stage staging`.
3. Run the smoke test on staging, and `redflagged evaluate` on your sample set ([testing.md](testing.md)).
4. Deploy production: approve the `production` environment in GitHub, or
   `bash scripts/deploy.sh --stage production`.

## Rolling back

The quickest way back is to deploy the previous version again:

```bash
git checkout <last good commit>
bash scripts/deploy.sh --stage production --skip-image
```

`--skip-image` keeps the current sandbox image; leave it off if the sandbox was the problem. If a
deploy itself failed half-way, CloudFormation rolls the stack back on its own: wait for
`UPDATE_ROLLBACK_COMPLETE` before deploying again.

## Rotating keys

| Key | How |
|---|---|
| Telegram bot token | In @BotFather: `/revoke`, then `bash scripts/deploy.sh --update-secrets` (it also resets the webhook). |
| Google Fact Check key | Create a new key in Google Cloud, `bash scripts/deploy.sh --update-secrets`, then delete the old key. |
| Fingerprint key | Don't rotate unless it leaked: every remembered answer is forgotten (checks run again). |
| Business API keys | `redflagged add-api-key "<name>"` for the new key; disable the old one in DynamoDB (`disabled: true`). |

Lambdas read secrets when they start; after rotating, new answers use the new key within minutes.

## Backups and the restore drill

DynamoDB keeps point-in-time backups for 35 days. Practise a restore **before** launch, then every
quarter:

1. DynamoDB → the memory table → Backups → *Restore to point in time* → a new table name.
2. Deploy a staging stack pointing at the restored table, or compare item counts with the console.
3. Write down how long it took. Delete the restored table.

S3 buckets don't need backups: incoming files are deleted after 24 hours and evidence after 7 days by
design. The photo collection and models bucket are rebuilt from their sources.

## Costs to watch

The NAT gateway for the sandbox network (~35 USD/month even when idle), Fargate minutes per link
check, SageMaker endpoints if you host models (they bill every hour), and Bedrock per answer. Delete
test stacks with `bash scripts/deploy.sh --teardown`.

## Before launch

- [ ] Restore drill done and timed.
- [ ] Outside security test booked (sandbox escape, API abuse, webhook spoofing).
- [ ] Privacy policy, terms and the DPDP checklist in [privacy.md](privacy.md) reviewed by a lawyer.
- [ ] Sample sets pass per language ([testing.md](testing.md)).
- [ ] Someone named reviews "This answer was wrong" feedback every day.
