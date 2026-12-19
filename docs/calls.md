# Add Red Flagged to the call

**Status:** built and tested with fakes and a local server. **Not yet tested with a real Twilio
number or a real phone call.** Treat the first real calls as a trial.

## Why it works this way

Android and iPhone do not let any normal app hear a phone call, even with the user's permission.
So Red Flagged joins the call the way a person would: the user adds our phone number to the call
(a normal conference call), and our server listens and sends warnings to their screen.

1. An unknown number calls. Red Flagged's warning has a button: **Add Red Flagged**.
2. The app asks the server for a **one-time 6-digit code** (single use, valid 10 minutes).
3. The app opens the dialer with our number and the code filled in (`tel:NUMBER,,CODE#`). The user
   taps **Add call / Call**, then **Merge** when we answer. Apps cannot press Add call or Merge for
   the user; Android only allows that for the phone's own dialer app.
4. Our line checks the code, then **tells everyone on the call** (English and Hindi, three times so
   the other person hears it after the merge): *"This call is being checked for fraud by Red Flagged.
   Audio is not recorded."*
5. The call audio streams to speech-to-text (Amazon Transcribe). Finished sentences go through the
   same rules as call mode (CallGuard): asking for an OTP or PIN, arrest threats with money demands,
   two scam-like sentences in a row.
6. Warnings appear on the user's phone as loud notifications within a few seconds.
7. Protection stops when the call ends, when the user taps **Stop**, or after **60 minutes**.

**What is kept:** the warnings (text) and, while the call lasts, the text of the last 30 seconds.
**Never kept:** audio, recordings, full transcripts. Everything expires within 2 hours.

## Limits

* Needs **conference calling** (Jio, Airtel and Vi support it; some prepaid plans may not).
* The user must tap Add call and Merge themselves.
* The caller hears the announcement. That is required for consent, and it also deters scammers.
* Speech-to-text quality on noisy phone lines varies, especially for Punjabi (not offered by
  Transcribe streaming); Hindi (`hi-IN`) also follows Hinglish.
* It costs money per minute (below).

## Parts

| Part | Where |
|---|---|
| App button, code screen, live warnings | `mobile/android` (`ProtectCallActivity`, `CallWatchService`) |
| `POST /v1/calls/protect`, `GET /v1/calls/protect/{id}/alerts` | API Lambda (`entrypoints/api.py`) |
| Phone line: Twilio webhooks and the audio stream | `entrypoints/telephony_server.py` (`redflagged telephony`), an ECS service on AWS |
| Codes, consent limits, warnings | `application/call_protection.py` |
| Audio to warnings | `application/protected_stream.py`, `adapters/transcribe_stream.py` |
| Twilio signatures, answers (TwiML), audio decoding | `adapters/twilio.py` |

Every Twilio webhook must carry a valid `X-Twilio-Signature`. An audio stream is accepted only with
the session token our own answer contains, and only while that session is active.

## Set it up (Twilio)

1. **Twilio account:** sign up at twilio.com. For an Indian number, Twilio asks for business documents
   (regulatory bundle); this can take days. For a first trial you can use any Twilio number with
   voice; Indian users would then call an international number, which costs them more.
2. **Buy a number** with Voice. Note it as `+91...` (or the trial number).
3. **Save the auth token in AWS:** Secrets Manager → Store a new secret → Other type → Plaintext:
   `{"auth_token":"..."}`, name `redflagged/staging/twilio`. Copy its ARN.
4. **A domain** for the phone line (e.g. `calls.yourdomain.com`) and an **ACM certificate** for it in
   ap-south-1 (Certificate Manager → Request → DNS validation).
5. **Build and push the phone-line image** (from the repository root):
   ```bash
   aws ecr create-repository --repository-name redflagged-telephony
   docker buildx build --platform linux/amd64 -f infra/telephony.Dockerfile \
     -t <account>.dkr.ecr.ap-south-1.amazonaws.com/redflagged-telephony:v1 --push .
   ```
6. **Deploy** with these extra parameters: `TelephonyEnabled=true`, `JoinNumber=+91...`,
   `TelephonyImageUri=<image@sha256:...>`, `TelephonyDomain=calls.yourdomain.com`,
   `TelephonyCertificateArn=<arn>`, `TelephonyVpcId=<vpc>`, `TelephonySubnets=<two public subnets in
   different zones>`, `TwilioSecretArn=<arn>`.
7. **Point the domain** at the `TelephonyLoadBalancerDns` output (a CNAME record).
8. **In Twilio**, on your number: *A call comes in* → Webhook → `https://calls.yourdomain.com/v1/telephony/twilio/voice`
   (HTTP POST); *Call status changes* → `https://calls.yourdomain.com/v1/telephony/twilio/status`.
9. In the app, make sure the server address is your API; tap **Add Red Flagged** during a test call.

### Trying it from your computer

```bash
pip install -e ".[telephony]"
```

Then expose port 8093 over https (for example `ngrok http 8093`), set `RF_JOIN_NUMBER`,
`TELEPHONY_PUBLIC_URL=https://<tunnel>`, `TELEPHONY_PUBLIC_WSS=wss://<tunnel>/telephony/stream`,
`TWILIO_AUTH_TOKEN` (type it with `read -sx` in fish; never paste it into a chat), and AWS login
(`aws sso login`, for Transcribe), then run `redflagged telephony --port 8093` next to
`redflagged serve`. Set the Twilio webhooks to the tunnel address.

## Costs (check current prices)

| Item | Roughly |
|---|---|
| Twilio Indian number | a monthly fee, plus regulatory setup |
| Twilio inbound voice + Media Streams | per minute of protected call |
| Amazon Transcribe streaming | per second of audio (about $0.024 per minute in many regions) |
| Load balancer + one small Fargate task | about $25–35 a month while switched on |

**Exotel** (Indian provider, often cheaper for Indian numbers) also streams call audio. It would be a
second `CallLine` adapter next to `adapters/twilio.py`; not built yet.

## Before real users: checklist (not legal advice)

- [ ] A lawyer reviews call monitoring under Indian law (IT Act 2000, Telegraph/Telecommunications Act
      2023 rules, TRAI rules) and the **DPDP Act 2023** (consent, purpose, deletion).
- [ ] The announcement is heard by every party (test with real calls on Jio, Airtel and Vi).
- [ ] Privacy policy explains: no recording, text warnings only, 2-hour deletion.
- [ ] Twilio's own terms for call monitoring and Media Streams are followed.
- [ ] Abuse limits checked: codes are single use and expire in 10 minutes; 6 protected calls per
      device per hour; 60-minute limit per call.
- [ ] A test with a person pretending to be a scammer (OTP request, "digital arrest") gives a warning
      within a few seconds.
