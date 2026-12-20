# Every AWS service Red Flagged uses

Red Flagged runs entirely on AWS. One rule holds everywhere: **our own rules decide the verdict;
AI services only read, translate, recognise or explain.** If any service is switched off, missing
or fails, the app keeps working, and a failed check answers "Not sure", never a clean result.

Region: Asia Pacific (Mumbai) `ap-south-1`. Check that each optional service and model is offered
there before switching it on.

## What each service does for the person using Red Flagged

| Service | What it does for the user | On by default? | Switch (stack parameter) | Cost notes |
|---|---|---|---|---|
| **AWS Lambda** | Runs every step: receives the message, runs the checks, writes the answer | Yes | — | Pay per use; free tier covers testing |
| **Amazon API Gateway** | The address the apps, web page and Telegram talk to | Yes | — | Pay per request |
| **Amazon SQS** | Holds incoming messages so a rush is never lost | Yes | — | Almost free |
| **AWS Step Functions** | Runs the needed checks side by side, with time limits and retries | Yes | — | Per state change |
| **Amazon ECS on AWS Fargate** | The throwaway computer that opens suspicious links and tools | Yes | — | Per second while a check runs |
| **Amazon ECR** | Stores the throwaway computer's image | Yes | — | Cents |
| **Amazon VPC (NAT gateway)** | A sealed network: the throwaway computer can reach the internet, never our data | Yes | `SandboxSubnets` | ~$35/month (the main fixed cost) |
| **Amazon DynamoDB** | Remembers answers (so repeats are instant), consent and language | Yes | — | Almost free at test volume |
| **Amazon S3** | Keeps uploads for 24 hours and evidence videos for 7 days | Yes | — | Cents |
| **AWS KMS** | Encrypts everything stored | Yes | — | ~$1/month |
| **AWS Secrets Manager** | Keeps the Telegram token and API keys out of the code | Yes | — | ~$0.40 per secret per month |
| **Amazon CloudFront** (with AWS Shield Standard) | One HTTPS address for the web pages and the API (`/v1/*`), with DDoS protection | Yes | `WebHosting` | Per request; free tier covers testing |
| **Amazon CloudWatch** | Logs (never message text) and alarms | Yes | — | Almost free |
| **Amazon SNS** | Emails you when an alarm fires | Yes | `AlarmEmail` | Free |
| **AWS Budgets** | Emails at 25%, 50% and 80% of your monthly limit | Yes | `MonthlyBudgetUsd` | Free |
| **Amazon Textract** | Reads the words and links in **screenshots**, so a screenshot of a scam is checked like the message itself | Yes | `TextractEnabled` | Per page (one screenshot = one page) |
| **Amazon Comprehend** | Answers in the **person's own language** when they have not chosen one, and finds **personal data** ("this contains your card number, don't forward it") | Yes | `ComprehendEnabled` | Per 100 characters; only short texts are sent |
| **Amazon Translate** | Gives the **reasons in Hindi and Punjabi** when Bedrock is off | Yes | `TranslateEnabled` | Per character; answers are cached |
| **Amazon Rekognition** | Spots **famous faces used to sell money offers** (fake celebrity investment ads) | Yes | `RekognitionEnabled` | Per image; only asked when the picture's words push money |
| **Amazon GuardDuty Malware Protection for S3** | **Scans every uploaded app or tool file for malware** | No | `MalwareScanEnabled` | Per GB scanned |
| **Amazon Bedrock** | Rewrites the reasons in **simple words** (it never decides) | No | `BedrockModelId` | Per token |
| **Amazon Bedrock Guardrails** | Filters what Bedrock reads and writes | No | `BedrockGuardrailId`, `BedrockGuardrailVersion` | Per text unit |
| **Amazon Polly** | **Reads the answer aloud** as a voice message (Hindi, English) | Yes | `PollyEnabled` | Per character |
| **Amazon Transcribe** | **Live call warnings**: turns speech into text for the call guard | When used | — | Per second of audio |
| **Amazon SageMaker** | Hosts trained models later (MuRIL for messages, a deepfake detector) | No | `TextEndpointName`, `DeepfakeEndpointName` | Endpoints cost per hour: delete test ones |

## How the AI pieces fit the rules

| Service | What its output becomes | Can it decide Danger? |
|---|---|---|
| Textract | The screenshot's words, checked by the message and link checks | No: it only reads |
| Comprehend (language) | Which language we answer in | No |
| Comprehend (personal data) | A 🔒 privacy note under the answer | No: never part of the verdict |
| Translate | The same reasons, in Hindi or Punjabi (checked: no "safe", no new links) | No |
| Rekognition | A famous face **plus** money-offer words is one STRONG signal (`celeb_endorsement`) | Only together with a second independent signal |
| GuardDuty | Malware found is PROOF (`malware_scan`) | Yes: it found malware |
| Bedrock | Simple-words explanation, checked by code; Guardrails can block it | No: the verdict is fixed before it is asked |

## Switching services on and off

On AWS, set the stack parameters above (`sam deploy --parameter-overrides TextractEnabled=false ...`).
Each switch also removes that service's permissions from the Lambda functions.

On your own computer, AWS AI services are off. Turn them on with your AWS login:

```bash
export RF_USE_AWS_AI=1
```

Then Textract helps Tesseract read screenshots, Comprehend picks languages and finds personal data,
Translate translates reasons, and Rekognition looks for fake celebrity offers. GuardDuty scanning
needs the S3 bucket, so it only runs on AWS. `redflagged prepare-data` also uses Comprehend to hide
names in training data when `RF_USE_AWS_AI=1`.

## Bedrock model and guardrail

Pick a model you have **enabled in the Bedrock console** (Model access):

* `apac.amazon.nova-lite-v1:0`: Amazon Nova Lite through the Asia-Pacific cross-region inference
  profile. Works from Mumbai.
* `amazon.nova-lite-v1:0`: the same model called directly, if your region offers it.

Optionally create a guardrail (Bedrock → Guardrails) that blocks links and denies topics such as
"telling the user something is safe", publish a version, and pass `BedrockGuardrailId` and
`BedrockGuardrailVersion`. When the guardrail steps in, Red Flagged uses its ready-written answer.

## Limits to know

* Textract does not read Hindi or Punjabi script. Screenshots in those scripts need Tesseract (a
  Lambda layer on AWS); English and Hinglish screenshots work with Textract alone.
* Comprehend's personal-data finder reads English text only. Our own rules (cards with a valid
  checksum, Aadhaar with a valid checksum, PAN, OTPs, PINs, passwords, CVVs, account numbers) work
  in every language.
* Rekognition names people from its own list. A famous face alone is never a signal: news photos and
  film posters are full of them.
* GuardDuty scans files up to its size limits; files it cannot read (for example, with a password)
  make the scan check fail, so the answer is "Not sure".
