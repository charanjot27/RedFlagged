# Red Flagged: demo video brief and script

Everything needed to produce the hackathon demo video: the facts, the story, a scene-by-scene script
with voice-over and on-screen visuals, the screen recordings to capture, and the style.
Target length: **3 minutes** (a 60-second cut is at the end).

---

## 1. The product in one paragraph

**Red Flagged: "We open it before you do."** People in India receive fake KYC messages, "digital
arrest" calls, fake wedding-card apps and look-alike bank links every day, and get a few seconds to
decide with no proof. Red Flagged checks anything in one click: a message, link, screenshot, photo,
video, app file or caller. It opens suspicious things inside a **throwaway computer on AWS**, feeds
them **fake bait** (a fake OTP, a fake card, a fake key) and **records what they do with it**. The
answer is one of three: 🚩 **Danger**, ⚠️ **Not sure**, ✅ **Nothing bad found**. It never says "safe".
It comes with the proof and what to do next, in English, Hindi, Punjabi or Hinglish.

## 2. Key facts to show or say (all true)

- **One click, on every device:** web page, Android (🚩 keyboard inside WhatsApp, Share, copy menu,
  unknown-caller alerts), iPhone (🚩 keyboard, Share), Chrome/Edge/Brave/Firefox extension (🚩 next to
  selected text and links, WhatsApp Web too), Mac/Windows/Linux app (highlight + ⌘/Ctrl+Shift+R),
  Telegram bot, REST API, and an MCP server for AI agents.
- **Proof, not guesses:** the throwaway browser fills in a fake OTP and records a video. If the page
  sends that OTP anywhere, that is proof of a scam.
- **Rules decide, AI explains:** a small tested rule makes the verdict; AI only rewrites the reasons
  in simple words, and code checks the AI's words (no "safe", no new links).
- **Built on AWS (25 services):** Bedrock + Guardrails, Textract, Rekognition, Comprehend, Translate,
  Polly, Transcribe, GuardDuty, SageMaker, Lambda, Step Functions, ECS Fargate, API Gateway, SQS,
  DynamoDB, S3, KMS, Secrets Manager, ECR, VPC, CloudFront + Shield Standard, CloudWatch, SNS, Budgets.
- **One command to deploy:** `bash scripts/deploy.sh`.
- **Red Flagged Shield for developers:** one line, `redflagged_shield.protect()`, warns before
  passwords, API keys, Aadhaar, PAN or card numbers leave an app.
- **Quality:** 700+ automated tests across backend, Android, iPhone, extension, desktop and SDKs, run
  on every change in GitHub Actions, along with secret, dependency and image scans.
- **Privacy:** originals deleted within 24 hours, phone numbers stored only as keyed hashes, call
  audio never stored, nothing sent before the user agrees.
- **Helpline line used in Danger answers:** "If you have already lost money, call 1930."

## 3. Characters and story

- **Asha (mother, 52, Ludhiana)** gets WhatsApp forwards and calls from unknown numbers. Prefers Hindi or Punjabi.
- **Rohan (her son, 26, developer)** builds apps with AI coding tools.
- Story arc: *a scam arrives → one tap → proof → calm, clear next step*. Then the developer angle,
  then how it is built on AWS, then the call to action.

---

## 4. Scene-by-scene script (3:00)

Format per scene: **time · visual (what is on screen) · voice-over (VO) · on-screen text (OST)**.

### Scene 1: The hook (0:00–0:15)
- **Visual:** close-up of a phone. A WhatsApp message pops in: *"Dear Customer, your SBI YONO account
  will be BLOCKED TODAY. Update KYC: sbi-kyc-update…/login. Enter the OTP."* A thumb hovers over the link.
- **VO:** "Every day, millions of Indians get a message like this. You have a few seconds to decide,
  and no way to know."
- **OST:** `₹ thousands of crores lost to online fraud every year` (keep the claim general; no specific figure)

### Scene 2: Meet Red Flagged (0:15–0:25)
- **Visual:** the Red Flagged logo 🚩 and the tagline animate in on a clean background.
- **VO:** "Red Flagged. We open it before you do."
- **OST:** `Red Flagged: we open it before you do`

### Scene 3: One tap inside WhatsApp (0:25–0:50)
- **Visual (screen recording, Android):** Asha long-presses the message → **Share → Red Flagged**.
  "Checking… we are opening it so you don't have to." Then the answer card: **🚩 DANGER** with
  reasons: *"The message asks for your OTP"*, *"The address looks like sbi.co.in, but it is a
  different website"*, and *"If you have already lost money, call 1930."*
- **VO:** "Asha just shares it with Red Flagged. In seconds she gets a clear answer and the reason:
  this link only pretends to be SBI, and real banks never ask for your OTP."
- **OST:** `One tap. A clear answer. The reason why.`

### Scene 4: The proof: the throwaway phone (0:50–1:15)
- **Visual (screen recording, web page result):** the evidence video plays: a fake bank page opens in a
  phone-sized browser, a fake OTP is typed in, the page sends it away. A label: *"Fake OTP 482913 was
  sent to another website"*. Then the "What we checked" list expands.
- **VO:** "Red Flagged doesn't guess. It opens the link inside a throwaway computer on AWS, types a
  fake OTP, and records what happens. If the page steals the fake OTP, that's proof, and you can watch it."
- **OST:** `Fake bait. Real proof.`

### Scene 5: Everywhere she needs it (1:15–1:40)
Fast montage, about 4 seconds each:
1. **Android keyboard:** Asha copies a forward, taps 🚩 on her keyboard → the answer appears above the keys.
2. **Screenshot:** she shares a screenshot of a scam SMS → 🚩 Danger (the words and link were read).
3. **Unknown call:** the phone rings from an unknown number → notification *"🚩 5 people reported this
   number. Don't share any OTP."*
4. **Hindi:** the same answer switches to हिन्दी.
5. **Laptop:** Rohan highlights a message on WhatsApp Web → a 🚩 button appears beside it → answer card.
6. **Mac:** highlight text, press ⌘⇧R → popup answer.
- **VO:** "On her keyboard. In screenshots. When an unknown number calls. In Hindi, Punjabi or English.
  And on every laptop: highlight anything, one shortcut, done."
- **OST:** `Android · iPhone · Web · Chrome · Mac · Windows · Telegram`

### Scene 6: For developers: Red Flagged Shield (1:40–2:05)
- **Visual (code editor + terminal):** Rohan adds one line:
  ```python
  import redflagged_shield

  redflagged_shield.protect()
  ```
  He runs his app; the terminal shows:
  `🚩 Red Flagged Shield: an AWS access key (AKIA…EF) is about to be sent to api.unknown-site.example`.
  Then block mode stops it.
- **VO:** "Rohan builds with AI coding tools. One line of Red Flagged Shield watches everything his app
  sends, and stops passwords, API keys, Aadhaar and card numbers before they leave. AI agents can
  check a link with Red Flagged before they open it."
- **OST:** `One line. No leaks.`

### Scene 7: Built on AWS (2:05–2:35)
- **Visual:** an animated architecture diagram (see section 6). Icons light up as the VO names them.
- **VO:** "Under the hood, it's built on AWS. API Gateway and Lambda take the request. Step Functions
  runs the checks in parallel. The throwaway computer is a fresh, sealed container on ECS Fargate. Textract
  reads screenshots, Rekognition catches fake celebrity offers, Comprehend and Translate answer in
  your language, GuardDuty scans app files for malware, Bedrock with Guardrails explains it in simple
  words, and Polly reads it aloud. Rules decide; AI only explains. All of it deploys with one command."
- **OST:** `25 AWS services · one command: bash scripts/deploy.sh`

### Scene 8: Trust and privacy (2:35–2:48)
- **Visual:** three clean bullets appear one by one over a calm background.
- **VO:** "It never says 'safe'. If a check can't finish, it says 'Not sure'. Originals are deleted
  within a day, and call audio is never stored."
- **OST:** `Never "safe" · Proof with every Danger · Your data deleted fast`

### Scene 9: Close (2:48–3:00)
- **Visual:** Asha smiles, deletes the scam message. Cut to the logo, the GitHub link and the call to action.
- **VO:** "Red Flagged. Before you trust it, we open it."
- **OST:** `🚩 Red Flagged` · `github.com/charanjot27/RedFlagged` · `Lost money? Call 1930`

---

## 5. Screen recordings to capture (shot list)

Record at 1080p (phone: vertical 1080×1920; desktop: 1920×1080). Use the local server (`redflagged serve`) or the AWS address.

| # | What to record | Input to use |
|---|---|---|
| 1 | Android: WhatsApp → Share → Red Flagged → Danger card | Text: *"Your SBI KYC is pending. Share the OTP sent to your phone now or your account will be blocked today. Update: https://sbi-kyc-update.example/login"* |
| 2 | Web page: paste the same text → result, "What to do now", "What we checked" | Same text |
| 3 | Evidence video of the throwaway browser | Any link check result with a video (the web page shows it) |
| 4 | Android 🚩 keyboard checking a copied forward | *"Aapka bijli connection aaj raat kat jayega. Turant OTP batao."* |
| 5 | Screenshot check | The test image `fake-sbi-kyc-sms.png` (fake SBI KYC SMS) |
| 6 | Unknown-caller notification | A call from a number not in contacts |
| 7 | Language switch to हिन्दी on the web page | Any check |
| 8 | Chrome extension on WhatsApp Web: select text → 🚩 → card | Any scam text |
| 9 | Mac app: highlight text → ⌘⇧R → popup | Any scam text |
| 10 | Terminal: Shield warning and block | `python -c "import redflagged_shield, urllib.request; redflagged_shield.protect(); urllib.request.urlopen('https://example.com/?key=AKIA' + 'QX7RZ3TESTABCDEF')"` |
| 11 | `bash scripts/deploy.sh` final lines showing the Web address | Your deploy |
| 12 | Ordinary message → ✅ Nothing bad found (to show it isn't alarmist) | *"Meeting moved to 4 pm tomorrow, see you at the office."* |

Only use **made-up** examples. Never show real phone numbers, real names or real keys on screen.

## 6. Architecture diagram for Scene 7

Show left to right, lighting each group as it is named:

```text
[Phone / Web / Extension / Desktop / Telegram / Shield]
        │
 CloudFront (+ Shield Standard) → API Gateway → Lambda → SQS → Step Functions
                                                              │
        ┌───────────────────────────── checks ───────────────┴─────────────────────┐
        │ ECS Fargate throwaway computer (fake bait + video)                        │
        │ Textract (screenshots) · Rekognition (celebrity scams) · GuardDuty (malware)│
        │ Comprehend (language, personal data) · SageMaker (models)                 │
        └───────────────────────────────┬──────────────────────────────────────────┘
                                  Rules decide
                                        │
                     Bedrock + Guardrails (simple words) → Translate → Polly (voice)
                                        │
                                 Answer to the user
 Storage: DynamoDB (memory) · S3 (24 h / 7 days) · KMS · Secrets Manager
 Calls: Transcribe (live) → call guard          Ops: CloudWatch · SNS · Budgets
```

## 7. Style

- **Tone:** calm, protective, confident; never scary. Short sentences. Indian English voice-over; an
  optional Hindi version of the VO.
- **Colours:** Red Flagged red `#B3261E` for Danger and the logo; amber `#8A5A00` for Not sure; green
  `#1F6F43` for Nothing bad found; warm off-white background `#FBFAF7`; dark text `#1D1D1F`.
- **Type:** a clean sans-serif (Inter or Noto Sans; Noto Sans Devanagari and Gurmukhi for Indian scripts).
- **Music:** light, hopeful, low under the VO; a soft "ding" when a verdict appears.
- **Captions:** burned-in captions for every VO line (many viewers watch muted).

## 8. 60-second cut

1. (0–8 s) The scam message arrives. VO: "You get a few seconds to decide."
2. (8–25 s) Share → Red Flagged → 🚩 Danger with reasons. VO: "One tap. A clear answer and the reason."
3. (25–38 s) The evidence video: the fake OTP is stolen. VO: "We open it in a throwaway computer on AWS and record the proof."
4. (38–50 s) Montage: keyboard, screenshot, unknown call, Chrome, Mac, Shield. VO: "On every device, and one line for developers."
5. (50–60 s) AWS logos and the close. VO: "Built on AWS. Red Flagged: before you trust it, we open it."

## 9. Hindi voice-over lines (optional)

- Hook: "हर दिन लाखों लोगों को ऐसे मैसेज आते हैं। सोचने के लिए कुछ ही सेकंड मिलते हैं।"
- Tagline: "Red Flagged: हम पहले खोलते हैं, ताकि आपको न खोलना पड़े।"
- Result: "एक टैप, और साफ़ जवाब: यह लिंक SBI जैसा दिखता है, पर SBI नहीं है। बैंक कभी OTP नहीं माँगते।"
- Close: "भरोसा करने से पहले, Red Flagged से जाँचें।"
