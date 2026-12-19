# 🚩 Red Flagged

> **We open it before you do.** Paste a message, link or screenshot, or share an app file, and in one
> click Red Flagged tells you 🚩 **Danger**, ⚠️ **Not sure** or ✅ **Nothing bad found**, with the
> reasons and what to do next, in English, हिन्दी, ਪੰਜਾਬੀ or Hinglish.

Red Flagged opens suspicious things in a **throwaway computer**, gives them **fake details** (a fake
OTP, a fake card, a fake AWS key) and watches what they do with them. Rules decide the answer; AI
only explains it. It never says "safe".

## Use it in 1 click

| Where | How | Guide |
|---|---|---|
| 🌐 **Any browser** | Open the web page, paste or drop anything, press **🚩 Check** | `redflagged serve` → http://127.0.0.1:8080 |
| 🤖 **Android** | 🚩 keyboard, Share → Red Flagged, copy menu, warnings on unknown calls | [mobile/android](mobile/android/README.md) |
| 📱 **iPhone** | 🚩 keyboard and Share → Red Flagged | [mobile/ios](mobile/ios/README.md) |
| 🧩 **Chrome, Edge, Brave, Firefox** | 🚩 next to selected text and links (WhatsApp Web too) | [extension](extension/README.md) |
| 💻 **Mac, Windows, Linux** | Highlight anything, press ⌘/Ctrl + Shift + R | [desktop](desktop/README.md) |
| ✈️ **Telegram** | Forward anything to the bot | [docs/user-guide.md](docs/user-guide.md) |
| 🔌 **Developers** | REST API with an OpenAPI 3.1 spec | [docs/openapi.yaml](docs/openapi.yaml), `/api.html` |

Plain-language guide for families: [docs/user-guide.md](docs/user-guide.md).
Put it on AWS with one command: `bash scripts/deploy.sh --email you@example.com`
([docs/aws-setup.md](docs/aws-setup.md)). Run it day to day: [docs/operations.md](docs/operations.md).

**Status, honestly:** everything runs and is tested on a normal computer and in GitHub Actions
(Python, browser, Android, iPhone, desktop and extension tests). It has not yet been deployed to a
real AWS account or tried with real users. The message model is a rules baseline until MuRIL is
trained; the deepfake check has no detector yet. No accuracy claims are made.

## Rules we never break

1. Never say "safe". The best answer is "Nothing bad found".
2. If a check fails, the answer is "Not sure".
3. Rules decide (`domain/verdict.py`). AI only explains, and its words are checked by code.
4. Suspicious items run only in a throwaway computer with no real keys and no AWS role.
5. Bait is always fake. 6. Keep as little as possible. 7. Danger always comes with evidence.

## Architecture

```mermaid
flowchart LR
  subgraph Apps
    W[Web page] & A[Android / iPhone] & X[Browser extension] & DK[Desktop app] & TG[Telegram]
  end
  Apps --> GW[API Gateway<br/>HTTP API + WebSocket]
  GW --> L[Lambda: intake, API, dispatcher]
  L --> Q[SQS queue]
  L --> M[(DynamoDB memory<br/>KMS encrypted)]
  L --> SF[Step Functions manager]
  SF --> C[Lambda checks: message, news,<br/>photo, app, tool text]
  SF --> BOX[Fargate throwaway computer<br/>no AWS role, sealed network]
  C --> AI[Optional AWS AI: Textract, Comprehend,<br/>Translate, Rekognition, Bedrock]
  C --> R[Rules decide]
  BOX --> R
  R --> E[Explain: Bedrock, checked by code<br/>Speak: Polly]
  E --> Apps
  CALL[Phone call] --> T[Transcribe] --> CG[Call guard]
  S3[(S3: files 24 h,<br/>evidence 7 days)] --- L
  GD[GuardDuty, CloudWatch alarms, Budgets] -.watch.- GW
```

Optional AWS AI services are switched on by stack settings; without them the same checks run with
built-in rules and open-source tools ([docs/aws-ai.md](docs/aws-ai.md)).

Clean architecture: `domain` (pure rules) ← `application` (use cases, ports) ← `adapters`
(DynamoDB, S3, Telegram, Bedrock, SageMaker, sandbox) ← `entrypoints` (Lambda handlers, CLI).

| # | Component | Code | Runs locally | Needs on AWS |
|---|---|---|---|---|
| 1 | Spam call detection | `application/call_guard.py`, `entrypoints/call_socket.py`, `web/call.*` | Yes (browser speech) | Transcribe, WebSocket API |
| 2 | Scam message detection | `checks/message.py`, `adapters/heuristic_text_model.py`, `models/muril/` | Yes (rules model) | SageMaker endpoint (optional) |
| 3 | Fraud link check | `checks/link.py`, `checks/link_domain.py`, `sandbox/taste_link.py` | Yes (Playwright) | Fargate |
| 4 | Fake app check | `checks/app.py`, `adapters/apk_reader.py` | Yes | Lambda |
| 5 | Fake news forwards | `checks/news.py`, `adapters/google_factcheck.py` | Needs fact-check key | Bedrock (optional) |
| 6 | Cheapfake detection | `checks/photo.py`, `adapters/photo_index.py` | Yes | S3 photo collection |
| 7 | Morphed photo check | `checks/photo.py`, `adapters/image_tools.py` | Yes | Lambda |
| 8 | Deepfake check | `checks/deepfake.py` | Not sure without a detector | SageMaker endpoint |
| 9 | AI tool check | `checks/tool.py`, `sandbox/taste_tool.py` | Yes (strace) | Fargate |
| 10 | Secret guard | `guard/` (`redflagged-guard`) | Yes, only locally | Nothing |
| 11 | Telegram bot | `application/conversation.py`, `entrypoints/intake.py`, `dispatcher.py` | Yes (long polling) | API Gateway, Lambda, SQS |
| 12 | Manager | `application/manager.py`, `infra/statemachine.asl.json` | Yes (threads) | Step Functions |
| 13 | Instant memory | `adapters/sqlite_store.py`, `adapters/dynamodb.py` | Yes (SQLite) | DynamoDB, S3, KMS |
| 14 | Verdict and reply | `domain/verdict.py`, `application/reply.py` | Yes (templates) | Bedrock, Polly (optional) |

## Quick start (your own computer, no AWS)

```bash
python3.13 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,sandbox,apk,guard]"
python -m playwright install chromium
pytest -q
```

Check things from the command line:

```bash
redflagged check text "Your SBI KYC is pending. Share the OTP sent to your phone to avoid blocking"
redflagged check link https://example.com
redflagged check file ./suspicious.apk
redflagged check file ./some-mcp-server.zip --purpose "reads my GitHub issues"
redflagged-guard scan .
```

Local data (memory, blobs, evidence videos) goes in `.redflagged/`; set `LOCAL_DATA_DIR` to move it.
If your network only reaches the internet through a proxy, set `RF_PROXY=http://host:port` so the
throwaway browser can open links.

The 🚩 button on every device:

| Where | What | Guide |
|---|---|---|
| Android | 🚩 keyboard, Share, copy menu, unknown-caller warnings | [mobile/android/README.md](mobile/android/README.md) |
| iPhone | 🚩 keyboard and Share | [mobile/ios/README.md](mobile/ios/README.md) |
| Chrome, Edge, Brave, Firefox | 🚩 next to selected text and links, right-click → Check | [extension/README.md](extension/README.md) |
| Mac, Windows, Linux | menu-bar/tray app: copy, press ⌘/Ctrl+Shift+R | [desktop/README.md](desktop/README.md) |
| Any browser | web page at `/` | below |
| Your own code and AI agents | Red Flagged Shield: one line warns before keys, passwords, Aadhaar or card numbers leave your program; MCP connector for AI agents | [sdk/README.md](sdk/README.md) |

Calls: no app can listen to a call on the same phone. "Add Red Flagged to the call" merges a Red
Flagged number into the call (with an announcement), and warnings appear on the phone:
[docs/calls.md](docs/calls.md). It is off until a Twilio number is connected.

Screenshots: install Tesseract (macOS `brew install tesseract tesseract-lang`, Ubuntu
`apt-get install tesseract-ocr tesseract-ocr-hin tesseract-ocr-pan`) and Red Flagged reads the words
and links in a screenshot and checks them like a forwarded message. Without it, pictures are
checked only as photos.

Testing and data tools (see [docs/testing.md](docs/testing.md)):

```bash
redflagged evaluate tests/samples/eval/sample_set.csv   # misses and false alarms per group
redflagged prepare-data collected.csv cleaned.csv       # remove personal details before labelling
redflagged index-photos photos.csv                      # add fact-checked photos in bulk
python scripts/load_test.py --help                      # webhook load test (staging)
```

Run the Telegram bot on your computer (long polling, no webhook needed):

```bash
export TELEGRAM_BOT_TOKEN=...   # from @BotFather
redflagged bot
```

Web version: `redflagged serve`, then open http://127.0.0.1:8080 to check a message, link, photo,
video or app file in your browser (with the evidence page and live call mode, `/call.html`). Create an API key with `redflagged add-api-key "my team"`.

## What you need to supply

| Thing | Needed for | Where |
|---|---|---|
| Telegram bot token | the bot | @BotFather in Telegram |
| AWS account (credits help) | anything on AWS | three accounts are best: staging, production, sandbox |
| Bedrock model access in `ap-south-1` | simple-words explanations (optional) | Bedrock console → Model access; check the model is offered in Mumbai |
| Google Fact Check Tools API key | news check (without it news answers "Not sure") | Google Cloud console |
| SageMaker endpoint with MuRIL | better message scores (optional) | train with `models/muril/train.py` |
| Deepfake detector endpoint | deepfake check (optional, stays a clue) | your own model |
| An email address | alarms and budget alerts | stack parameter `AlarmEmail` |

Costs to watch: always-on SageMaker endpoints, NAT gateways for the sandbox subnets, and Fargate
minutes per link or tool. Budget alerts at 25/50/80% are in the template.

Deploying: `bash scripts/deploy.sh` or step by step in [docs/aws-setup.md](docs/aws-setup.md). Operations:
[docs/operations.md](docs/operations.md). API: [docs/openapi.yaml](docs/openapi.yaml). Contract between checks:
[docs/contract.md](docs/contract.md). Privacy: [docs/privacy.md](docs/privacy.md).
Final testing: [docs/testing.md](docs/testing.md). Decisions: [docs/decisions/](docs/decisions/). Alarms: [docs/runbooks/](docs/runbooks/).
