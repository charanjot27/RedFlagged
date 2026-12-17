# Harmless link samples

Written by us for tests. Nothing here is real malware, and nothing leaves the test machine:
`fake_bank_kyc.html` "steals" the fake details our sandbox types and posts them to
`http://localhost:<same port>/collect`, a local handler that throws them away.

| File | Expected |
| --- | --- |
| `fake_bank_kyc.html` | Two steps (mobile, then OTP). Bait leaks to `localhost`, video recorded, PROOF |
| `recipe.html` | No form, no leak |
