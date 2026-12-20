#!/usr/bin/env bash
# Red Flagged: deploy to AWS in one command, for beginners.
#
#   bash scripts/deploy.sh --email you@example.com            # first deploy (asks for your keys)
#   bash scripts/deploy.sh                                     # update after code changes
#   bash scripts/deploy.sh --dry-run                           # show every step, change nothing
#   bash scripts/deploy.sh --teardown                          # delete what this script created
#
# Options: --stage staging|production (default staging), --region (default ap-south-1),
#          --email ADDRESS (alarms and budget), --subnet ID --security-group ID (use your own network),
#          --update-secrets (type the keys again), --skip-image (keep the current sandbox image), --yes.
# More stack settings: RF_EXTRA_PARAMETERS="BedrockModelId=... WebOrigin=https://..." bash scripts/deploy.sh
#
# Your keys are typed with hidden input, sent straight to AWS Secrets Manager through a pipe, and
# never printed, saved to disk or kept in shell history.

set -euo pipefail

STAGE="staging"
REGION="${AWS_REGION:-ap-south-1}"
EMAIL=""
SUBNET=""
SECURITY_GROUP=""
DRY_RUN=0
TEARDOWN=0
YES=0
UPDATE_SECRETS=0
SKIP_IMAGE=0
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STATE_DIR="${RF_STATE_DIR:-$ROOT/.redflagged}"

# ---- output ---------------------------------------------------------------------------------

if [ -t 1 ]; then BOLD=$'\033[1m'; RED=$'\033[31m'; GREEN=$'\033[32m'; RESET=$'\033[0m'; else BOLD=""; RED=""; GREEN=""; RESET=""; fi
step() { printf '\n%s==> %s%s\n' "$BOLD" "$1" "$RESET"; }
ok() { printf '%s✓%s %s\n' "$GREEN" "$RESET" "$1"; }
warn() { printf '%s!%s %s\n' "$RED" "$RESET" "$1" >&2; }
die() { printf '%s✗ %s%s\n' "$RED" "$1" "$RESET" >&2; exit 1; }

# Runs a command that changes something. In --dry-run it is only printed.
run() {
  if [ "$DRY_RUN" = 1 ]; then printf '  [dry-run] %s\n' "$*"; return 0; fi
  "$@"
}

confirm() {
  [ "$YES" = 1 ] && return 0
  local answer
  read -r -p "$1 [y/N] " answer
  case "$answer" in [yY]*) return 0 ;; *) return 1 ;; esac
}

usage() { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --stage) STAGE="${2:?}"; shift 2 ;;
    --region) REGION="${2:?}"; shift 2 ;;
    --email) EMAIL="${2:?}"; shift 2 ;;
    --subnet) SUBNET="${2:?}"; shift 2 ;;
    --security-group) SECURITY_GROUP="${2:?}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    --teardown) TEARDOWN=1; shift ;;
    --update-secrets) UPDATE_SECRETS=1; shift ;;
    --skip-image) SKIP_IMAGE=1; shift ;;
    --yes|-y) YES=1; shift ;;
    -h|--help) usage 0 ;;
    *) warn "Unknown option: $1"; usage 1 ;;
  esac
done

case "$STAGE" in staging|production) ;; *) die "--stage must be staging or production" ;; esac
STACK="redflagged-$STAGE"
NETWORK_STACK="redflagged-$STAGE-network"
export AWS_REGION="$REGION" AWS_DEFAULT_REGION="$REGION"
mkdir -p "$STATE_DIR"

# ---- checks ---------------------------------------------------------------------------------

step "Checking your tools"
for tool in aws sam docker python3 curl; do
  command -v "$tool" >/dev/null 2>&1 || die "$tool is not installed. On a Mac: brew install awscli aws-sam-cli; install Docker Desktop."
done
ok "aws, sam, docker, python3 and curl are installed"

step "Checking your AWS login"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text 2>/dev/null)" \
  || die "You are not logged in to AWS. Run: aws sso login   (or aws configure sso the first time)"
ok "Logged in to AWS account $ACCOUNT, region $REGION"

stack_output() {
  aws cloudformation describe-stacks --stack-name "$1" --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" \
    --output text 2>/dev/null || true
}

# ---- teardown -------------------------------------------------------------------------------

if [ "$TEARDOWN" = 1 ]; then
  step "Deleting Red Flagged ($STACK) from account $ACCOUNT"
  warn "This deletes the bot, the API and the stored answers (the database is kept by AWS as a backup)."
  read -r -p "Type the stack name ($STACK) to confirm: " typed
  [ "$typed" = "$STACK" ] || die "Not confirmed. Nothing was deleted."
  run sam delete --stack-name "$STACK" --region "$REGION" --no-prompts
  if aws cloudformation describe-stacks --stack-name "$NETWORK_STACK" >/dev/null 2>&1; then
    run aws cloudformation delete-stack --stack-name "$NETWORK_STACK"
    ok "Network deletion started (stops the NAT gateway cost)"
  fi
  ok "Deleted. Your secrets and the sandbox image were kept; delete them in the AWS console if you want."
  exit 0
fi

# ---- secrets --------------------------------------------------------------------------------

secret_arn() {
  aws secretsmanager describe-secret --secret-id "$1" --query ARN --output text 2>/dev/null || true
}

# Sends JSON from stdin to Secrets Manager (never on the command line, never on disk).
store_secret() {
  local name="$1" arn="$2"
  if [ "$DRY_RUN" = 1 ]; then cat >/dev/null; printf '  [dry-run] store secret %s\n' "$name"; return 0; fi
  if [ -n "$arn" ] && [ "$arn" != "None" ]; then
    aws secretsmanager put-secret-value --secret-id "$name" --secret-string file:///dev/stdin >/dev/null
  else
    aws secretsmanager create-secret --name "$name" --secret-string file:///dev/stdin >/dev/null
  fi
}

ask_hidden() {
  local prompt="$1" value=""
  while [ -z "$value" ]; do
    read -r -s -p "$prompt: " value
    printf '\n' >&2
  done
  printf '%s' "$value"
}

random_hex() { python3 -c "import secrets; print(secrets.token_hex(32))"; }

step "Saving your keys in AWS Secrets Manager"
TELEGRAM_NAME="redflagged/$STAGE/telegram"
FACTCHECK_NAME="redflagged/$STAGE/factcheck"
TELEGRAM_ARN="$(secret_arn "$TELEGRAM_NAME")"
FACTCHECK_ARN="$(secret_arn "$FACTCHECK_NAME")"
BOT_TOKEN=""
WEBHOOK_SECRET=""

if [ -z "$TELEGRAM_ARN" ] || [ "$TELEGRAM_ARN" = "None" ] || [ "$UPDATE_SECRETS" = 1 ]; then
  BOT_TOKEN="$(ask_hidden "Telegram bot token (from @BotFather; typing is hidden)")"
  WEBHOOK_SECRET="$(random_hex)"
  python3 -c 'import json,sys; print(json.dumps({"bot_token": sys.stdin.readline().strip(), "webhook_secret": sys.argv[1], "fingerprint_key": sys.argv[2]}))' \
    "$WEBHOOK_SECRET" "$(random_hex)" <<<"$BOT_TOKEN" | store_secret "$TELEGRAM_NAME" "$TELEGRAM_ARN"
  TELEGRAM_ARN="$(secret_arn "$TELEGRAM_NAME")"
  [ "$DRY_RUN" = 1 ] && TELEGRAM_ARN="arn:aws:secretsmanager:$REGION:$ACCOUNT:secret:$TELEGRAM_NAME-dryrun"
  ok "Telegram key saved"
else
  ok "Telegram key already saved (use --update-secrets to change it)"
fi

if [ -z "$FACTCHECK_ARN" ] || [ "$FACTCHECK_ARN" = "None" ] || [ "$UPDATE_SECRETS" = 1 ]; then
  if confirm "Add a Google Fact Check API key now (needed for news checks)?"; then
    python3 -c 'import json,sys; print(json.dumps({"api_key": sys.stdin.readline().strip()}))' \
      <<<"$(ask_hidden "Google Fact Check API key (typing is hidden)")" | store_secret "$FACTCHECK_NAME" "$FACTCHECK_ARN"
    FACTCHECK_ARN="$(secret_arn "$FACTCHECK_NAME")"
    [ "$DRY_RUN" = 1 ] && FACTCHECK_ARN="arn:aws:secretsmanager:$REGION:$ACCOUNT:secret:$FACTCHECK_NAME-dryrun"
    ok "Fact-check key saved"
  else
    FACTCHECK_ARN=""
    warn "No fact-check key: news checks will answer \"Not sure\"."
  fi
else
  ok "Fact-check key already saved"
fi

# ---- sandbox image --------------------------------------------------------------------------

REPO="redflagged-sandbox"
REGISTRY="$ACCOUNT.dkr.ecr.$REGION.amazonaws.com"
IMAGE_FILE="$STATE_DIR/$STAGE-sandbox-image"
if [ "$SKIP_IMAGE" = 1 ] && [ -s "$IMAGE_FILE" ]; then
  SANDBOX_IMAGE="$(cat "$IMAGE_FILE")"
  ok "Keeping the sandbox image $SANDBOX_IMAGE"
else
  step "Building the throwaway computer (sandbox image) - 10 to 20 minutes the first time"
  aws ecr describe-repositories --repository-names "$REPO" >/dev/null 2>&1 \
    || run aws ecr create-repository --repository-name "$REPO" --image-scanning-configuration scanOnPush=true >/dev/null
  if [ "$DRY_RUN" = 1 ]; then
    printf '  [dry-run] docker login to %s\n' "$REGISTRY"
  else
    aws ecr get-login-password | docker login --username AWS --password-stdin "$REGISTRY" >/dev/null
  fi
  TAG="$(date +%Y%m%d%H%M%S)"
  run docker buildx build --platform linux/amd64 -f "$ROOT/sandbox/Dockerfile" -t "$REGISTRY/$REPO:$TAG" --push "$ROOT"
  if [ "$DRY_RUN" = 1 ]; then
    DIGEST="sha256:dryrun"
  else
    DIGEST="$(aws ecr describe-images --repository-name "$REPO" --image-ids imageTag="$TAG" \
      --query 'imageDetails[0].imageDigest' --output text)"
  fi
  SANDBOX_IMAGE="$REGISTRY/$REPO@$DIGEST"
  [ "$DRY_RUN" = 1 ] || printf '%s' "$SANDBOX_IMAGE" >"$IMAGE_FILE"
  ok "Sandbox image ready"
fi

# ---- network --------------------------------------------------------------------------------

if [ -z "$SUBNET" ] || [ -z "$SECURITY_GROUP" ]; then
  SUBNET="$(stack_output "$NETWORK_STACK" PrivateSubnetId)"
  SECURITY_GROUP="$(stack_output "$NETWORK_STACK" SecurityGroupId)"
fi
if [ -z "$SUBNET" ] || [ "$SUBNET" = "None" ] || [ -z "$SECURITY_GROUP" ] || [ "$SECURITY_GROUP" = "None" ]; then
  step "Creating the sealed network for the throwaway computer"
  warn "This network costs about 35 USD a month (a NAT gateway), even when idle."
  confirm "Create it now?" || die "Stopped. Pass --subnet and --security-group to use your own network."
  run aws cloudformation deploy --stack-name "$NETWORK_STACK" --template-file "$ROOT/infra/network.yaml" \
    --parameter-overrides "Stage=$STAGE" --no-fail-on-empty-changeset
  SUBNET="$(stack_output "$NETWORK_STACK" PrivateSubnetId)"
  SECURITY_GROUP="$(stack_output "$NETWORK_STACK" SecurityGroupId)"
  [ "$DRY_RUN" = 1 ] && SUBNET="subnet-dryrun" && SECURITY_GROUP="sg-dryrun"
fi
ok "Network: subnet $SUBNET, security group $SECURITY_GROUP"

# ---- deploy ---------------------------------------------------------------------------------

EMAIL_FILE="$STATE_DIR/$STAGE-alarm-email"
if [ -z "$EMAIL" ] && [ -s "$EMAIL_FILE" ]; then EMAIL="$(cat "$EMAIL_FILE")"; fi
[ -n "$EMAIL" ] || read -r -p "Email address for alarms and budget alerts: " EMAIL
[ -n "$EMAIL" ] || die "An email address is needed for alarms."
printf '%s' "$EMAIL" >"$EMAIL_FILE"

OVERRIDES="Stage=$STAGE TelegramSecretArn=$TELEGRAM_ARN SandboxImageUri=$SANDBOX_IMAGE"
OVERRIDES="$OVERRIDES SandboxSubnets=$SUBNET SandboxSecurityGroup=$SECURITY_GROUP AlarmEmail=$EMAIL"
[ -n "$FACTCHECK_ARN" ] && [ "$FACTCHECK_ARN" != "None" ] && OVERRIDES="$OVERRIDES FactCheckSecretArn=$FACTCHECK_ARN"
OVERRIDES="$OVERRIDES ${RF_EXTRA_PARAMETERS:-}"  # e.g. "BedrockModelId=... WebOrigin=https://..."

CONFIG="$STATE_DIR/samconfig-$STAGE.toml"
cat >"$CONFIG" <<TOML
# Written by scripts/deploy.sh. Holds names and ARNs only, never key values.
version = 0.1
[default.deploy.parameters]
stack_name = "$STACK"
region = "$REGION"
capabilities = "CAPABILITY_IAM"
resolve_s3 = true
confirm_changeset = false
fail_on_empty_changeset = false
parameter_overrides = "${OVERRIDES% }"
TOML
ok "Settings written to ${CONFIG#"$ROOT"/}"

step "Building Red Flagged for AWS (in Docker, so it matches AWS's Linux)"
run sam build --template "$ROOT/infra/template.yaml" --use-container --build-dir "$STATE_DIR/build"

step "Deploying the $STACK stack (about 10 minutes)"
run sam deploy --template-file "$STATE_DIR/build/template.yaml" --config-file "$CONFIG"

WEBHOOK_URL="$(stack_output "$STACK" WebhookUrl)"
API_URL="$(stack_output "$STACK" ApiUrl)"
[ "$DRY_RUN" = 1 ] && WEBHOOK_URL="https://dryrun.example/telegram/webhook" && API_URL="https://dryrun.example/v1"

# ---- web pages ------------------------------------------------------------------------------

WEB_BUCKET="$(stack_output "$STACK" WebBucketName)"
WEB_URL="$(stack_output "$STACK" WebUrl)"
WEB_DIST="$(stack_output "$STACK" WebDistributionId)"
[ "$DRY_RUN" = 1 ] && WEB_BUCKET="dryrun-web-bucket" && WEB_URL="https://dryrun.cloudfront.net" && WEB_DIST="EDRYRUN"
if [ -n "$WEB_BUCKET" ] && [ "$WEB_BUCKET" != "None" ]; then
  step "Publishing the web pages (Amazon CloudFront)"
  # The pages call the API on the same address (/v1/* is routed to it), so config.js stays empty.
  run aws s3 sync "$ROOT/web/" "s3://$WEB_BUCKET/" --delete --only-show-errors
  run aws cloudfront create-invalidation --distribution-id "$WEB_DIST" --paths "/*" --output text --query Invalidation.Id
  ok "Web pages are live at $WEB_URL"
fi

# ---- Telegram -------------------------------------------------------------------------------

step "Connecting your Telegram bot"
if [ -z "$BOT_TOKEN" ] && [ "$DRY_RUN" != 1 ]; then
  SECRET_JSON="$(aws secretsmanager get-secret-value --secret-id "$TELEGRAM_NAME" --query SecretString --output text)"
  BOT_TOKEN="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["bot_token"])' <<<"$SECRET_JSON")"
  WEBHOOK_SECRET="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["webhook_secret"])' <<<"$SECRET_JSON")"
  unset SECRET_JSON
fi
if [ "$DRY_RUN" = 1 ]; then
  printf '  [dry-run] set Telegram webhook to %s\n' "$WEBHOOK_URL"
else
  # The token goes to curl through stdin (-K -), so it never shows in the process list.
  if printf 'url = "https://api.telegram.org/bot%s/setWebhook"\n' "$BOT_TOKEN" \
    | curl -fsS -K - --data-urlencode "url=$WEBHOOK_URL" --data-urlencode "secret_token=$WEBHOOK_SECRET" \
      --data-urlencode 'allowed_updates=["message","edited_message"]' >/dev/null; then
    ok "Telegram now sends messages to Red Flagged on AWS"
  else
    warn "Could not set the Telegram webhook. Run: redflagged set-webhook $WEBHOOK_URL"
  fi
fi
unset BOT_TOKEN WEBHOOK_SECRET

# ---- smoke test -----------------------------------------------------------------------------

step "Testing the deployed service"
if [ "$DRY_RUN" = 1 ]; then
  printf '  [dry-run] python3 scripts/smoke_test.py --api %s\n' "${API_URL%/v1}"
else
  python3 "$ROOT/scripts/smoke_test.py" --api "${API_URL%/v1}" || warn "Some smoke tests failed (see above)."
fi

step "Done"
[ -n "${WEB_URL:-}" ] && [ "$WEB_URL" != "None" ] && printf 'Web address:     %s\n' "$WEB_URL"
printf 'API address:     %s\n' "${API_URL%/v1}"
printf 'Telegram webhook: %s\n' "$WEBHOOK_URL"
printf 'Next: confirm the AWS emails (alarms, budget) in your inbox, then message your bot.\n'
