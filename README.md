# 🚩 Red Flagged

> **We open it before you do.**
> Forward a message, link, screenshot, app file or video, and in **one click** Red Flagged tells you
> 🚩 **Danger**, ⚠️ **Not sure** or ✅ **Nothing bad found**, with the proof and what to do next,
> in English, हिन्दी, ਪੰਜਾਬੀ or Hinglish.

India loses thousands of crores every year to fake KYC messages, "digital arrest" calls, fake
wedding-card apps and look-alike bank links. People get a few seconds to decide, and no proof.
Red Flagged gives them the proof.

**How it is different:** Red Flagged does not guess from the words alone. It opens the suspicious
thing inside a **throwaway computer on AWS**, gives it **fake bait** (a fake OTP, a fake card, a fake
AWS key) and **records what it does with it**. If a page sends the fake OTP somewhere, that is proof,
and the user sees the video.

---

## ✨ What it does

| | Feature | What the user gets |
|---|---|---|
| 💬 | **Scam messages** | "The message asks for your OTP. Banks never ask for it." |
| 🔗 | **Fake links** | Opened in a throwaway browser with fake details, plus a video of what the page did |
| 🖼️ | **Screenshots** | The words and links inside a picture are read and checked |
| 📦 | **Fake apps (.apk)** | "This *wedding card* can read your SMS." The app is read, never run |
| 📰 | **Fake news** | Matched against trusted fact-checkers, with the source link |
| 🧑‍🎤 | **Fake celebrity offers** | A famous face plus a money offer is flagged |
| 🖼️ | **Old or edited photos** | "This photo is from 2019, not today", with the changed parts marked |
| 📞 | **Unknown callers** | Report counts when it rings, and "Add Red Flagged to the call" for live warnings |
| 🔒 | **Privacy warnings** | "This message contains your card number. Don't forward it." |
| 🧑‍💻 | **AI tools and packages** | Run with fake secrets; caught if they touch them |
| 🛡️ | **Red Flagged Shield** | One line of code warns before passwords, keys, Aadhaar or card numbers leave your app |

**It never says "safe".** The best answer is "Nothing bad found". If any check fails, the answer
is "Not sure". **Rules decide; AI only explains**, and code checks the AI's words before anyone sees them.

---

## 📲 One click, on every device

| Where | How |
|---|---|
| 🌐 **Web** | Paste, drag a file, or paste a screenshot → **🚩 Check** |
| 🤖 **Android** | 🚩 keyboard inside WhatsApp, Share → Red Flagged, "Check with Red Flagged" in the copy menu, unknown-caller alerts |
| 📱 **iPhone** | 🚩 keyboard and Share → Red Flagged |
| 🧩 **Chrome · Edge · Brave · Firefox** | A 🚩 appears next to any selected text or link, including WhatsApp Web |
| 💻 **Mac · Windows · Linux** | Highlight anything, press **⌘/Ctrl + Shift + R** |
| ✈️ **Telegram** | Forward anything to the bot |
| 🔌 **Developers** | REST API ([OpenAPI 3.1](docs/openapi.yaml)) and **Shield** SDKs for Python and Node.js |
| 🤖 **AI agents** | MCP server: agents check a link before opening it |

---

## ☁️ Built on AWS

Red Flagged is designed AWS-first. The whole stack is infrastructure-as-code
([`infra/template.yaml`](infra/template.yaml), AWS SAM) and deploys with **one command**:

```bash
bash scripts/deploy.sh --email you@example.com
```

```mermaid
flowchart LR
  subgraph Users
    W[Web] & A[Android / iPhone] & X[Browser extension] & D[Desktop] & TG[Telegram] & SDK[Shield SDK / MCP]
  end
  Users --> CF[CloudFront<br/>+ Shield Standard] --> GW[API Gateway<br/>HTTP + WebSocket]
  GW --> L[Lambda<br/>intake · API · dispatcher]
  L --> Q[SQS] --> SF[Step Functions<br/>manager]
  L --> DB[(DynamoDB<br/>memory)]
  L --> S3[(S3<br/>files 24 h · evidence 7 d)]
  S3 --> GD[GuardDuty<br/>malware scan]
  SF --> CK[Lambda checks]
  SF --> BOX[ECS Fargate<br/>throwaway computer]
  CK --> TX[Textract<br/>screenshots]
  CK --> RK[Rekognition<br/>celebrity scams]
  CK --> CO[Comprehend<br/>language · personal data]
  CK --> SM[SageMaker<br/>MuRIL · deepfake]
  CK --> R{Rules decide}
  BOX --> R
  R --> BR[Bedrock + Guardrails<br/>simple words]
  BR --> TR[Translate<br/>हिन्दी · ਪੰਜਾਬੀ]
  TR --> PO[Polly<br/>voice reply]
  PO --> Users
  CALL[Phone call] --> TS[Transcribe<br/>live] --> R
```

| AWS service | What it does for the user |
|---|---|
| **Amazon Bedrock** (+ Guardrails) | Explains the answer in simple words; never decides it |
| **Amazon Textract** | Reads the words and links inside scam screenshots |
| **Amazon Rekognition** | Spots famous faces used in fake money offers |
| **Amazon Comprehend** | Picks the user's language; warns when a message contains their personal data |
| **Amazon Translate** | Gives every reason in Hindi and Punjabi |
| **Amazon Polly** | Speaks the answer, for people who prefer listening |
| **Amazon Transcribe** | Live text from calls for real-time scam warnings |
| **Amazon GuardDuty** | Scans uploaded app files for malware |
| **Amazon SageMaker** | Hosts the MuRIL message model and the deepfake detector |
| **AWS Lambda** | Runs the checks and the API, paying only per use |
| **AWS Step Functions** | Runs the needed checks in parallel, with time limits and retries |
| **Amazon ECS on Fargate** | The throwaway computer: a fresh, sealed container per suspicious item |
| **Amazon API Gateway** | HTTP API for every app, WebSocket for live calls |
| **Amazon SQS** | A sudden rush of messages is queued, never lost |
| **Amazon DynamoDB** | Remembers answers, so a repeated scam is answered instantly |
| **Amazon S3** | Files (deleted after 24 hours) and evidence videos (7 days) |
| **AWS KMS** · **Secrets Manager** | Encryption, and keys that never sit in code |
| **Amazon ECR** | The throwaway computer's image, scanned on push |
| **Amazon VPC** | A sealed network: the throwaway computer can reach the internet, nothing else |
| **Amazon CloudFront** · **AWS Shield Standard** | One fast HTTPS address for the web pages and the API, with DDoS protection |
| **Amazon CloudWatch** · **SNS** · **AWS Budgets** | Alarms, dashboards and spending alerts |

Every service, its cost and how to switch it on or off: [docs/aws-ai.md](docs/aws-ai.md).

---

## 🛡️ Red Flagged Shield: one line for developers

```python
import redflagged_shield

redflagged_shield.protect()  # warns before secrets or personal data leave your app
```

```js
require("@redflagged/shield").protect({ mode: "block" });
```

Or no code at all: `redflagged-shield run -- python app.py`. Shield sees AWS/GitHub/Stripe/AI keys,
passwords, OTPs, **Aadhaar** (checksum-verified), **PAN**, card numbers (Luhn) and Indian mobile
numbers *before* they leave the program, and can ask Red Flagged whether the destination is a trick.
Payloads never leave the machine. [sdk/README.md](sdk/README.md)

---

## 🚀 Try it in 2 minutes

```bash
git clone https://github.com/charanjot27/RedFlagged && cd RedFlagged
python3 -m venv .venv && . .venv/bin/activate      # fish: source .venv/bin/activate.fish
pip install -e ".[sandbox,apk]" && python -m playwright install chromium
redflagged serve                                    # open http://127.0.0.1:8080
```

From the terminal:

```bash
redflagged check text "Your SBI KYC is pending. Share the OTP sent to your phone now"
redflagged check link https://sbi-kyc-update.example/login
redflagged check file ./wedding_card.pdf.apk
```

Telegram bot: `TELEGRAM_BOT_TOKEN=… redflagged bot`. Full AWS deploy: [docs/aws-setup.md](docs/aws-setup.md).

---

## 🧱 How it decides

```text
Evidence  →  Rules  →  Verdict  →  Simple words
PROOF      we watched it do harm (the fake OTP was sent away)      → 🚩 Danger
STRONG ×2  two independent strong signals                          → 🚩 Danger
anything less, or any check that failed                            → ⚠️ Not sure
nothing found by every check                                       → ✅ Nothing bad found
```

Every check returns **evidence, never a verdict**. One small, tested function makes the decision
([`src/redflagged/domain/verdict.py`](src/redflagged/domain/verdict.py)). The code follows clean
architecture: `domain` (pure rules) → `application` (use cases) → `adapters` (AWS, Telegram, models)
→ `entrypoints` (Lambda handlers, CLI).

---

## ✅ Quality

| Part | Automated tests |
|---|---|
| Backend, rules and AWS adapters (Python) | 548 |
| Android app (unit + Robolectric + live-server contract) | 21 |
| iPhone app (XCTest on macOS) | 15 |
| Browser extension (logic + real Chromium) | 17 |
| Desktop app (unit + end-to-end in the real app) | 34 |
| Shield SDKs (Python + Node.js) | 81 |

GitHub Actions runs all of it on every change, with lint (ruff), strict typing (mypy), a secret
scan (gitleaks), a dependency scan (pip-audit), an image scan (Trivy), template checks (cfn-lint,
sam validate) and builds for Mac, Windows, Linux, Android and iPhone.

**Security by design:** a sealed throwaway computer with no AWS permissions, fake bait only, link
checks that block private networks on every redirect, keyed hashes instead of phone numbers,
originals deleted within 24 hours, no call audio ever stored, least-privilege IAM, encryption everywhere.

---

## 📁 Repository

| Folder | What is inside |
|---|---|
| [`src/redflagged`](src/redflagged) | Backend: rules, checks, AWS adapters, API, Telegram bot |
| [`sandbox`](sandbox) | The throwaway computer: link and tool watchers |
| [`infra`](infra) | AWS SAM template, Step Functions, network, call service |
| [`web`](web) | One-click web page, evidence, status and call pages |
| [`mobile/android`](mobile/android) · [`mobile/ios`](mobile/ios) | Phone apps with the 🚩 keyboard |
| [`extension`](extension) · [`desktop`](desktop) | Browser extension and desktop app |
| [`sdk`](sdk) | Red Flagged Shield (Python, Node.js) and the MCP server |
| [`guard`](guard) | Secret guard for AI coding agents |
| [`models`](models) | MuRIL training and evaluation |
| [`docs`](docs) | User guide, AWS setup, operations, privacy, API, testing |

## 🗺️ Roadmap

1. Train MuRIL on labelled Indian scam messages (Hindi, Punjabi, Hinglish, English).
2. WhatsApp Business channel and partnerships with banks and telecom operators.
3. Paid API and team dashboard for companies; the family bot stays free.

## 📞 Lost money to a scam?

Call **1930** (National Cyber Crime Helpline) at once, or report at **cybercrime.gov.in**.
