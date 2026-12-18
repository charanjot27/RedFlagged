# Privacy checklist

This is a working checklist, not legal advice. See a lawyer before the trial with real users.

| Item | Status | Where |
|---|---|---|
| Clear consent, in the user's language | Done | `/start` + `/agree` in `application/conversation.py`, texts in `application/wording.py` |
| Explain what is kept and for how long | Done | welcome text; this file |
| `/delete` erases a user's data | Done | `Conversation` → `store.delete_user` |
| Never save call audio | Done | audio goes browser → Transcribe; we receive finished sentences only; 30 s text window, deleted on disconnect |
| Tell the other person a call is transcribed | Done (on the consent screen) | `web/call.html` |
| No message text, OTPs or phone numbers in logs | Done, tested | `tests/unit/test_conversation.py::test_message_text_and_numbers_never_logged` |
| No training on user messages without separate permission | Done | feedback is stored for human review only |
| DPDP Act duties | To do | needs legal review |
| Appeal for site or tool owners marked Danger | To do | needs a contact form and reviewer |
| Licence review of every model, dataset and library | To do | before selling |

## What is kept

| Data | Kept for |
|---|---|
| Original file you sent | Deleted after the check; S3 lifecycle deletes anything left after 24 hours |
| Fingerprint (keyed hash) and verdict | Danger 30 days; Nothing bad found 1 hour (links, text) or 7 days (files); Not sure: not kept |
| Job and evidence | 7 days |
| Evidence video | 7 days |
| Your language and consent time | Until `/delete` |
| Scam-number reports | 90 days, as keyed hashes; one per person |
| Live-call text | Last 30 seconds, while connected (2 hours at most) |
