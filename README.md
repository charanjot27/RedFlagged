# Red Flagged

**Evidence-based scam detection for messages, links, files and calls, built on AWS.**

[![ci](https://github.com/charanjot27/RedFlagged/actions/workflows/ci.yml/badge.svg)](https://github.com/charanjot27/RedFlagged/actions/workflows/ci.yml)
[![sdk](https://github.com/charanjot27/RedFlagged/actions/workflows/sdk.yml/badge.svg)](https://github.com/charanjot27/RedFlagged/actions/workflows/sdk.yml)
[![desktop](https://github.com/charanjot27/RedFlagged/actions/workflows/desktop.yml/badge.svg)](https://github.com/charanjot27/RedFlagged/actions/workflows/desktop.yml)
[![ios](https://github.com/charanjot27/RedFlagged/actions/workflows/ios.yml/badge.svg)](https://github.com/charanjot27/RedFlagged/actions/workflows/ios.yml)
[![extension](https://github.com/charanjot27/RedFlagged/actions/workflows/extension.yml/badge.svg)](https://github.com/charanjot27/RedFlagged/actions/workflows/extension.yml)

Red Flagged inspects a suspicious item (a message, link, screenshot, photo, video, Android app,
developer tool or phone caller) and returns one of three verdicts: **Danger**, **Not sure** or
**Nothing bad found**, together with the evidence behind it and the next step for the user. Answers
are available in English, Hindi, Punjabi and Hinglish.

The system does not classify by text alone. Links and tools are **detonated in an isolated, single-use
Fargate container** that is fed **synthetic bait** (one-time passwords, card numbers, cloud keys) and
instrumented to observe where that bait goes. Exfiltration of bait is treated as proof. All other
signals are graded evidence, and a deterministic rule engine, not a model, produces the verdict.

---

## Contents

- [Problem](#problem)
- [Capabilities](#capabilities)
- [Architecture](#architecture)
- [AWS integration map](#aws-integration-map)
- [Verdict engine](#verdict-engine)
- [Sandbox and security model](#sandbox-and-security-model)
- [Clients and integrations](#clients-and-integrations)
- [API](#api)
- [Data handling](#data-handling)
- [Deployment](#deployment)
- [Local development](#local-development)
- [Testing and CI](#testing-and-ci)
- [Repository layout](#repository-layout)

---

## Problem

Phishing links that imitate banks, "re-KYC" messages that ask for an OTP, impersonation calls
("digital arrest"), trojanised APKs disguised as wedding invitations, and recycled news photos reach
users through WhatsApp, SMS and phone calls. Recipients have seconds to decide, no tooling to verify,
and existing filters give a score without explaining it. Red Flagged gives a verifiable answer:
what was checked, what was observed, and what to do now.

## Capabilities

| Item | Detection method | Evidence produced |
|---|---|---|
| Text message | Request-for-secret patterns (OTP/PIN/CVV *requests*, not warnings), urgency, money demands, arrest threats; MuRIL classifier on SageMaker | Strong signal when a secret is requested |
| Link | Look-alike domain analysis (edit distance, homoglyphs, punycode, brand-in-subdomain), RDAP domain age, then live detonation in a sandboxed Chromium with synthetic form input and request interception | **Proof** when bait leaves the page; screen recording |
| Screenshot | OCR (Amazon Textract, with a Tesseract fallback for Devanagari and Gurmukhi), then message and link analysis on the extracted text | As above |
| Android APK | Static parsing of the binary manifest (custom AXML parser, never executed), permission and receiver analysis, decoy-name detection | "Claims to be a document, can read SMS" |
| Photo | Perceptual hash and similarity search against a fact-checked image index; region-level diff after alignment; Amazon Rekognition celebrity detection combined with money-offer text | Original date/place mismatch, edited regions, celebrity-endorsement scam |
| News forward | Claim extraction (Amazon Bedrock), Google Fact Check Tools search restricted to IFCN signatories, relevance and rating check | "Fact-checkers (publisher) rate this false", with source link |
| Video | Frame and audio extraction (ffmpeg) for the deepfake detector hosted on SageMaker | Graded as a clue until the detector is validated |
| Developer tool / package / MCP server | Static scan for agent-directed instructions and install hooks; execution under `strace` with a synthetic home directory containing decoy credentials | **Proof** when decoy credentials are opened or transmitted |
| Uploaded file | Amazon GuardDuty Malware Protection for S3 | **Proof** on `THREATS_FOUND` |
| Phone call | Caller report counts at ring time; opt-in conference bridge with Amazon Transcribe streaming into a rule-based call guard | Live warning on OTP requests and threat-plus-payment patterns |
| Personal data in a forward | Rule-based detectors (Luhn, Verhoeff-validated Aadhaar, PAN) plus Amazon Comprehend PII | Privacy note, never part of the verdict |

## Architecture

```mermaid
flowchart LR
  subgraph Clients
    WEB[Web app] & AND[Android] & IOS[iOS] & EXT[Browser extension] & DESK[Desktop] & TG[Telegram] & SDK[Shield SDK / MCP]
  end

  Clients --> CF[Amazon CloudFront<br/>WebDistribution]
  CF -->|/*| WB[(S3 WebBucket)]
  CF -->|/v1/*| API[API Gateway HTTP API]
  TG --> API
  API --> INTAKE[Lambda IntakeFunction] --> SQS[SQS WorkQueue<br/>+ DeadLetters]
  SQS --> DISP[Lambda DispatcherFunction]
  API --> APIF[Lambda ApiFunction]
  DISP & APIF --> DDB[(DynamoDB MemoryTable)]
  DISP & APIF --> IN[(S3 IncomingBucket)]
  IN --> GD[GuardDuty MalwareProtectionPlan]
  DISP & APIF --> SFN[Step Functions Manager]

  SFN --> RUN[Lambda RunCheckFunction]
  SFN --> PREP[Lambda PrepareSandboxFunction] --> ECS[ECS Fargate SandboxTaskDefinition]
  ECS --> COL[Lambda CollectSandboxFunction]
  ECS --> EV[(S3 EvidenceBucket)]
  RUN --> TX[Textract] & RK[Rekognition] & CMP[Comprehend] & SM[SageMaker] & BRC[Bedrock: claim extraction]
  RUN & COL --> FIN[Lambda FinishFunction]
  FIN --> RULES{{Rule engine}}
  RULES --> BR[Bedrock + Guardrails] --> TR[Translate] --> PL[Polly]
  FIN --> DDB
  FIN --> Clients

  CALL[Phone call] --> TEL[ECS TelephonyService] --> TS[Transcribe streaming] --> CG[Call guard]
  WS[API Gateway WebSocket CallsApi] --> CSF[Lambda CallSocketFunction] --> CG
```

### Request lifecycle

```mermaid
sequenceDiagram
  participant U as User
  participant A as API / Intake
  participant D as Dispatcher
  participant M as DynamoDB
  participant S as Step Functions
  participant C as Checks (Lambda / Fargate)
  participant F as Finish

  U->>A: item (text, link, file)
  A->>D: SQS message
  D->>M: fingerprint lookup
  alt cached and still valid
    M-->>U: verdict immediately
  else new item
    D->>M: conditional claim (one run per item)
    D->>S: StartExecution(checks for this item type)
    S->>C: parallel checks, each with timeout, retry, catch
    C-->>S: evidence (never a verdict)
    S->>F: all results
    F->>F: rule engine decides
    F->>M: store verdict with TTL
    F-->>U: verdict, reasons, next steps, voice, evidence link
  end
```

## AWS integration map

Every service below is declared in [`infra/template.yaml`](infra/template.yaml) (AWS SAM) and called
from a named adapter, so each integration can be traced from infrastructure to code.

| Service | Role in the system | Template resources / parameters | Code |
|---|---|---|---|
| **Amazon API Gateway** | HTTP API for all clients and the Telegram webhook; WebSocket API for live call warnings | `HttpApi`, `CallsApi`, `CallsStage`, `Calls*Route` | [`entrypoints/api.py`](src/redflagged/entrypoints/api.py), [`entrypoints/intake.py`](src/redflagged/entrypoints/intake.py), [`entrypoints/call_socket.py`](src/redflagged/entrypoints/call_socket.py) |
| **AWS Lambda** | Intake, API, dispatch, per-check execution, sandbox orchestration, finalisation | `IntakeFunction`, `ApiFunction`, `DispatcherFunction`, `RunCheckFunction`, `PrepareSandboxFunction`, `CollectSandboxFunction`, `FinishFunction`, `CallSocketFunction` | [`entrypoints/`](src/redflagged/entrypoints) |
| **Amazon SQS** | Decouples webhook acknowledgement from processing; poison messages go to a DLQ | `WorkQueue`, `DeadLetters`, `DeadLetterAlarm` | [`adapters/sqs.py`](src/redflagged/adapters/sqs.py) |
| **AWS Step Functions** | Fan-out of only the checks an item needs; per-check timeout, retry, and catch to "not completed" | `Manager` ([`infra/statemachine.asl.json`](infra/statemachine.asl.json)) | [`adapters/stepfunctions.py`](src/redflagged/adapters/stepfunctions.py) |
| **Amazon ECS on AWS Fargate** | Single-use detonation container per link or tool; no task role | `SandboxCluster`, `SandboxTaskDefinition`, `SandboxExecutionRole` | [`adapters/sandbox_fargate.py`](src/redflagged/adapters/sandbox_fargate.py), [`sandbox/`](sandbox) |
| **Amazon ECR** | Sandbox and telephony images, scanned on push | `SandboxImageUri`, `TelephonyImageUri` | [`sandbox/Dockerfile`](sandbox/Dockerfile), [`scripts/deploy.sh`](scripts/deploy.sh) |
| **Amazon VPC** | Private subnets with NAT-only egress for the sandbox; no inbound rules | `SandboxSubnets`, `SandboxSecurityGroup` | [`infra/network.yaml`](infra/network.yaml) |
| **Amazon DynamoDB** | Single-table store: verdict cache, job state, evidence, consent, rate limits, caller reports; TTL and conditional writes | `MemoryTable` | [`adapters/dynamodb.py`](src/redflagged/adapters/dynamodb.py) |
| **Amazon S3** | Incoming items (24 h lifecycle), evidence (7 days), models, photo index, web assets | `IncomingBucket`, `EvidenceBucket`, `ModelsBucket`, `PhotoIndexBucket`, `WebBucket` | [`adapters/s3.py`](src/redflagged/adapters/s3.py) |
| **Amazon CloudFront** | One HTTPS origin for the web app and `/v1/*`; AWS Shield Standard | `WebDistribution`, `WebOriginAccess`, `WebBucketPolicy` | [`web/`](web) |
| **Amazon Textract** | Text and link extraction from screenshots | `TextractEnabled` | [`adapters/aws_textract.py`](src/redflagged/adapters/aws_textract.py) |
| **Amazon Rekognition** | Celebrity detection for endorsement scams | `RekognitionEnabled` | [`adapters/aws_rekognition.py`](src/redflagged/adapters/aws_rekognition.py), [`checks/celebrity.py`](src/redflagged/application/checks/celebrity.py) |
| **Amazon Comprehend** | Dominant-language detection; PII detection for privacy notes and dataset redaction | `ComprehendEnabled` | [`adapters/aws_comprehend.py`](src/redflagged/adapters/aws_comprehend.py) |
| **Amazon Translate** | Reasons in Hindi and Punjabi, validated before use | `TranslateEnabled` | [`adapters/aws_translate.py`](src/redflagged/adapters/aws_translate.py) |
| **Amazon Bedrock** | Claim extraction for news; plain-language explanation of a fixed verdict | `BedrockModelId` | [`adapters/bedrock.py`](src/redflagged/adapters/bedrock.py) |
| **Amazon Bedrock Guardrails** | Content filtering on explanation input and output | `BedrockGuardrailId`, `BedrockGuardrailVersion` | [`adapters/bedrock.py`](src/redflagged/adapters/bedrock.py) |
| **Amazon Polly** | Spoken replies (Hindi and English neural voices) | `PollyEnabled` | [`adapters/polly.py`](src/redflagged/adapters/polly.py) |
| **Amazon Transcribe** | Streaming speech-to-text for the browser call page and the conference bridge | `CallSocketFunction`, `TelephonyService` | [`entrypoints/call_session.py`](src/redflagged/entrypoints/call_session.py), [`adapters/transcribe_stream.py`](src/redflagged/adapters/transcribe_stream.py) |
| **Amazon GuardDuty** | Malware Protection for S3 on uploaded files | `MalwareProtectionPlan`, `MalwareProtectionRole` | [`adapters/aws_guardduty.py`](src/redflagged/adapters/aws_guardduty.py), [`checks/malware.py`](src/redflagged/application/checks/malware.py) |
| **Amazon SageMaker** | Hosting for the MuRIL message classifier and the deepfake detector | `TextEndpointName`, `DeepfakeEndpointName` | [`adapters/sagemaker.py`](src/redflagged/adapters/sagemaker.py), [`models/muril/`](models/muril) |
| **Elastic Load Balancing** | TLS termination for the telephony media stream | `TelephonyLoadBalancer`, `TelephonyListener` | [`entrypoints/telephony_server.py`](src/redflagged/entrypoints/telephony_server.py) |
| **AWS KMS** | Customer-managed key for the table, buckets and queues | `DataKey`, `DataKeyAlias` | template |
| **AWS Secrets Manager** | Bot token, webhook secret, fingerprint key, third-party API keys | `TelegramSecretArn`, `FactCheckSecretArn`, `TwilioSecretArn` | [`adapters/secrets.py`](src/redflagged/adapters/secrets.py) |
| **Amazon CloudWatch** | Structured logs (no message content), metric filter on Danger verdicts, alarms | `DeadLetterAlarm`, `FailedWorkflowAlarm`, `LongJobsAlarm`, `SlowRepliesAlarm`, `DangerSpikeAlarm` | [`docs/runbooks/`](docs/runbooks) |
| **Amazon SNS** | Alarm notifications | `AlarmTopic` | template |
| **AWS Budgets** | Spend alerts at 25 %, 50 % and 80 % | `Budget` | template |
| **AWS IAM** | Least-privilege role per function; the sandbox task has no role | per-function `Policies` | template |

**AWS open-source tooling:** AWS SAM CLI (build and deploy), AWS SDK for Python (Boto3/botocore,
including `Stubber` for adapter tests), AWS CLI v2 (deployment script), the `amazon-transcribe`
streaming SDK, `cfn-lint`, and the `aws-actions/configure-aws-credentials` and `aws-actions/setup-sam`
GitHub Actions (OIDC deployment, no stored keys). Per-service cost notes and switches:
[`docs/aws-ai.md`](docs/aws-ai.md).

## Verdict engine

Each check returns a `CheckResult` with graded evidence (`PROOF`, `STRONG`, `CLUE`) and a completion
flag. The verdict is produced by a single deterministic function,
[`domain/verdict.py`](src/redflagged/domain/verdict.py):

| Condition | Verdict |
|---|---|
| Any `PROOF`, or `STRONG` evidence from two independent checks | **Danger** |
| Any evidence below that threshold, or any check that did not complete | **Not sure** |
| Every check completed with no evidence | **Nothing bad found** |

Design constraints enforced in code and tests:

- No model output can set or change a verdict. Bedrock receives the decided verdict and its evidence
  and returns wording only; the wording is rejected if it claims safety, introduces links, or
  contradicts the verdict, and a localised template is used instead.
- A failed, timed-out or unconfigured check can only lower confidence (**Not sure**), never produce
  a clean result. Optional AWS checks are routed only when enabled.
- "Safe" is never returned. The most favourable outcome is "Nothing bad found".
- Danger always carries evidence the user can inspect.

The codebase follows a ports-and-adapters layout: `domain` (pure rules, standard library only),
`application` (use cases and ports), `adapters` (AWS, Telegram, models) and `entrypoints` (Lambda
handlers, CLI, local server). The domain and application layers are type-checked with `mypy --strict`.

## Sandbox and security model

| Control | Implementation |
|---|---|
| Isolation | Fresh Fargate task per item, no IAM task role, write-protected application files, private subnet, no inbound rules |
| Egress control | Every request, including each redirect hop, is resolved and refused if it targets private, loopback, link-local, CGNAT, metadata (169.254.169.254), 6to4 or Teredo ranges; logging egress proxy |
| Bait | Generated per run and never real: test-range card numbers, Aadhaar-like numbers that fail Verhoeff, non-routable phone prefixes |
| Result transport | Report and video uploaded through one-time presigned S3 URLs; the container holds no AWS credentials |
| Tool analysis | Synthetic `HOME` with decoy cloud, SSH, Git and package-registry credentials; `strace` on open, connect, execve and sendto |
| APK analysis | Static only, with zip-bomb, path-traversal, size and time limits |
| Identity | Phone numbers, messages and links stored as HMAC-SHA256 fingerprints keyed from Secrets Manager |
| Supply chain | pip-audit, Trivy image scan and gitleaks on every change |
| Delivery | GitHub OIDC to AWS; production deploys gated by a GitHub environment |

## Clients and integrations

| Client | Integration | Source |
|---|---|---|
| Web | Paste, drag-and-drop or pasted screenshot; evidence page; status page | [`web/`](web) |
| Android | Input method with a check key, share target, `PROCESS_TEXT` action, `CallScreeningService` with report lookup and the conference-bridge flow | [`mobile/android/`](mobile/android) |
| iOS | Keyboard extension and share extension (XcodeGen) | [`mobile/ios/`](mobile/ios) |
| Browser | Manifest V3 extension for Chromium browsers and Firefox: inline control on selected text and links, context menu | [`extension/`](extension) |
| Desktop | Electron tray application for macOS, Windows and Linux: a global shortcut checks the current selection or clipboard | [`desktop/`](desktop) |
| Telegram | Webhook bot with consent, language selection, deletion and caller reporting | [`application/conversation.py`](src/redflagged/application/conversation.py) |
| Developers | **Red Flagged Shield** for Python and Node.js: instruments outbound HTTP to block or report credentials and personal identifiers before they leave a process; zero-code activation | [`sdk/`](sdk) |
| AI agents | MCP server exposing `check_link`, `check_message`, `scan_for_secrets` and `check_file` | [`sdk/python/src/redflagged_shield/mcp.py`](sdk/python/src/redflagged_shield/mcp.py) |
| Coding agents | Secret guard: runs an agent against a copy of the project with secrets replaced by decoys, under a Cedar egress policy | [`guard/`](guard) |

## API

OpenAPI 3.1 specification: [`docs/openapi.yaml`](docs/openapi.yaml).

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/devices` | Issue a device key (no personal data) |
| `POST` | `/v1/checks` | Submit text, a link or a file |
| `GET` | `/v1/checks/{id}` | Verdict, localised reply, evidence and a short-lived read-only evidence link |
| `POST` | `/v1/checks/{id}/feedback` | Report a wrong answer for human review |
| `GET` | `/v1/links/quick` | Address-only link analysis (no detonation), about one second |
| `GET`/`POST` | `/v1/numbers/{number}`, `/report` | Caller report count; one report per device |
| `POST` | `/v1/calls/session` | Short-lived token and signed Transcribe URL for live call protection |
| `POST`/`GET` | `/v1/calls/protect`, `/alerts` | Conference-bridge join code and live alerts |
| `GET` | `/v1/health` | Dependency health for monitoring |
| `POST` | `/telegram/webhook` | Telegram updates, verified by secret header |

## Data handling

| Data | Retention |
|---|---|
| Uploaded originals | Deleted after processing; an S3 lifecycle rule removes anything left after 24 hours |
| Evidence recordings | 7 days |
| Verdict cache | Danger 30 days; clean link or text 1 hour; clean file 7 days; Not sure is not cached |
| Job records | 7 days |
| Caller reports | Keyed hashes, 90 days |
| Call audio | Never stored; only a rolling 30-second text window is kept during a call |

Logs exclude message text, OTPs and phone numbers. Users can erase their data with `/delete`.
Details: [`docs/privacy.md`](docs/privacy.md).

## Deployment

The full stack is deployed with one command. Secrets are read with hidden input and written directly
to Secrets Manager. The script builds the sandbox image for `linux/amd64`, provisions the network
stack if needed, runs `sam build --use-container` and `sam deploy`, publishes the web app to
CloudFront, registers the Telegram webhook and runs a smoke test.

```bash
bash scripts/deploy.sh --email you@example.com      # --dry-run, --stage, --region, --teardown
```

Manual steps, parameters and GitHub OIDC setup: [`docs/aws-setup.md`](docs/aws-setup.md).
Operations, alarms and recovery drills: [`docs/operations.md`](docs/operations.md).

## Local development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,sandbox,apk]" && python -m playwright install chromium
redflagged serve                                    # web app and API on http://127.0.0.1:8080
redflagged check text "Your KYC is pending. Share the OTP sent to your phone now"
redflagged check link https://sbi-kyc-update.example/login
redflagged evaluate tests/samples/eval/sample_set.csv
```

Optional: install Tesseract for local screenshot OCR. The AWS AI services can be used locally with
`RF_USE_AWS_AI=1` and AWS credentials.

## Testing and CI

| Suite | Tests | Runner |
|---|---|---|
| Backend: domain, checks, AWS adapters (botocore Stubber), API, pipeline, browser tests | 548 | pytest |
| Android: unit, Robolectric UI flows, live-server contract | 21 | Gradle, JUnit |
| iOS core | 15 | XCTest on macOS |
| Browser extension: logic and real Chromium | 17 | node:test, Playwright |
| Desktop: unit and end-to-end in the packaged app | 34 | node:test, Playwright Electron |
| Shield SDKs (Python, Node.js) | 81 | pytest, node:test |

GitHub Actions also runs ruff, mypy (strict), gitleaks, pip-audit, Trivy, cfn-lint, `sam validate`,
shellcheck and Android lint, and builds the sandbox image, the Android APK, the iOS targets and
desktop installers for macOS, Windows and Linux. Evaluation methodology and the release checklist:
[`docs/testing.md`](docs/testing.md).

## Repository layout

```text
src/redflagged/
  domain/          evidence model, verdict rules, fingerprints, retention, routing
  application/     use cases, ports, checks, reply composition, call guard
  adapters/        AWS (DynamoDB, S3, SQS, Step Functions, Fargate, Textract, Rekognition,
                   Comprehend, Translate, Bedrock, Polly, Transcribe, GuardDuty, SageMaker),
                   Telegram, OCR, image and video tools
  entrypoints/     Lambda handlers, CLI, local server, telephony server
sandbox/           detonation container: link and tool watchers, egress proxy
infra/             SAM template, state machine, network stack, telephony image
web/               web app, evidence, status and API pages
mobile/            Android and iOS apps
extension/         browser extension
desktop/           desktop app
sdk/               Red Flagged Shield (Python, Node.js) and MCP server
guard/             secret guard for coding agents
models/            MuRIL training, evaluation and inference
docs/              setup, operations, privacy, API, testing, decisions, runbooks
tests/             unit, contract and integration tests, samples
```
