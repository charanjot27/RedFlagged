# Deploying to AWS

Nothing here has been run against a real account yet. Follow it on **staging** first.

**The easy way:** one command does every step below for you, asks for your keys with hidden input,
and tests the result at the end:

```bash
bash scripts/deploy.sh --email you@example.com
```

Run it again after code changes (it only rebuilds what changed). `--dry-run` shows every step without
changing anything; `--teardown` deletes what it created. The sections below explain the same steps by
hand, for when you want to understand or change them.

## 0. Accounts and region

* Three accounts are best: staging, production, sandbox (throwaway computers). AWS Organizations.
* Region `ap-south-1` (Mumbai). Before starting, confirm there: Bedrock model access for the model
  you choose (or use a cross-region inference profile), Transcribe Streaming `hi-IN` and `en-IN`,
  Polly voice `Kajal` (neural) for `hi-IN`/`en-IN`. Polly has no Punjabi voice: Punjabi replies are text.
* Tools: AWS CLI v2, SAM CLI, Docker, Python 3.13.

## 1. Secrets (never in the repository)

```bash
aws secretsmanager create-secret --name redflagged/staging/telegram \
  --secret-string '{"bot_token":"<from BotFather>","webhook_secret":"<random 32+ chars>","fingerprint_key":"<random 64 hex>"}'
# optional
aws secretsmanager create-secret --name redflagged/staging/factcheck --secret-string '{"api_key":"<google key>"}'
```

Generate random values with `python -c "import secrets; print(secrets.token_hex(32))"`.
`webhook_secret` may only use `A-Z a-z 0-9 _ -` (Telegram's rule).

## 2. Sandbox network

In the sandbox account (or a separate VPC): private subnets whose only route out is a NAT gateway
(or the logging proxy), no peering to other VPCs, and a security group with **no inbound** rules
and outbound 80/443 only. Note the subnet ids and security group id.

## 3. Sandbox image

```bash
aws ecr create-repository --repository-name redflagged-sandbox --image-scanning-configuration scanOnPush=true
docker build -f sandbox/Dockerfile -t redflagged-sandbox .
docker tag redflagged-sandbox <account>.dkr.ecr.ap-south-1.amazonaws.com/redflagged-sandbox:v1
docker push <account>.dkr.ecr.ap-south-1.amazonaws.com/redflagged-sandbox:v1
```

Use the pushed image **digest** (`...@sha256:...`) as `SandboxImageUri`.

## 4. Deploy

```bash
sam build --template infra/template.yaml
sam deploy --guided --stack-name redflagged-staging --capabilities CAPABILITY_IAM
```

Parameters: `Stage`, `TelegramSecretArn`, `FactCheckSecretArn` (optional), `BedrockModelId`
(optional), `SandboxImageUri`, `SandboxSubnets`, `SandboxSecurityGroup`, `AlarmEmail`,
`MonthlyBudgetUsd`. Confirm the SNS email subscription.

## 5. Point Telegram at the webhook

```bash
export TELEGRAM_BOT_TOKEN=... TELEGRAM_WEBHOOK_SECRET=...   # the same values as in the secret
redflagged set-webhook "$(aws cloudformation describe-stacks --stack-name redflagged-staging \
  --query "Stacks[0].Outputs[?OutputKey=='WebhookUrl'].OutputValue" --output text)"
```

## 6. Web pages

Put `web/` on S3 + CloudFront (HTTPS is required for the microphone). Edit `web/config.js`:
`apiBase` = the `ApiUrl` output without `/v1`, `callsUrl` = the `CallsWebSocketUrl` output.
Set the stack parameter `WebOrigin` to the pages' address (e.g. `https://app.example.com`) so the
browser may call the API. `index.html` is the check page; `evidence.html` and `call.html` link from it.

## 7. Paid API keys

```bash
REDFLAGGED_MODE=aws TABLE_NAME=<MemoryTableName output> redflagged add-api-key "Acme Ltd"
```

## 8. Automatic deploys from GitHub (optional)

Until this is set up, the `deploy` workflow skips itself with a notice instead of failing.

1. In each AWS account, add GitHub as an identity provider: IAM → Identity providers → Add
   provider → OpenID Connect, URL `https://token.actions.githubusercontent.com`, audience
   `sts.amazonaws.com`.
2. Create a role that trusts it, limited to this repository, for example the condition
   `token.actions.githubusercontent.com:sub` = `repo:<owner>/<repo>:environment:staging`
   (and `...:environment:production` for the production role). Give it permission to deploy the
   stack (CloudFormation, S3 for SAM artifacts, ECR push, IAM pass-role for the stack's roles).
3. In the GitHub repository: Settings → Secrets and variables → Actions → Variables, add:

| Variable | Value |
|---|---|
| `AWS_DEPLOY_ROLE_ARN` | the staging role ARN (setting this turns deploys on) |
| `AWS_PRODUCTION_DEPLOY_ROLE_ARN` | the production role ARN |
| `ECR_REGISTRY` | `<account>.dkr.ecr.ap-south-1.amazonaws.com` |
| `STAGING_PARAMETERS` | the other stack parameters, e.g. `TelegramSecretArn=... AlarmEmail=...` |
| `PRODUCTION_PARAMETERS` | the same for production |

4. Settings → Environments → `production` → Required reviewers: add yourself, so production
   deploys wait for your approval.

No AWS keys are stored in GitHub: the workflow gets short-lived credentials each run.

## 9. Before launch

Run the sample set on staging, practise a DynamoDB point-in-time restore, book an outside
security test, and read the AWS Acceptable Use Policy (ask AWS in writing before handling real malware).

## Known gaps

* Reading screenshots needs Tesseract in the dispatcher and API Lambdas (a Lambda layer or a
  container image). Without it, screenshots are checked only as photos (Not sure at best).
* Video checks in Lambda need `ffmpeg`: add an ffmpeg Lambda layer or run `run_check` as a
  container image for `deepfake` and `cheapfake` on videos. Without it those checks report Not sure.
* Gradual (10%) releases: add `AutoPublishAlias` and `DeploymentPreference` once traffic exists.
