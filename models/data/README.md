# Message data

CSV, UTF-8, one message per row:

| column | meaning |
| --- | --- |
| text | the message |
| label | normal, bank_kyc, prize, job, threat, delivery, family_emergency, other_scam |
| language | en, hi, pa, hinglish |
| source | where it came from (dataset name, "own", "synthetic") |
| licence | cc0, cc-by, mit, apache-2.0, own, consented, or the dataset's licence |

Rules:
- Check every dataset's licence before *selling*: some are for research only. `train.py` refuses
  rows that are not cleared unless you pass `--allow-research-only`.
- Remove phone numbers, account numbers and names of real people before adding rows.
- Two people label each row before it is used for a release decision.
- `sample_messages.csv` is synthetic and for tests only.

Large data files are not committed to the repository; keep them in the model bucket.
