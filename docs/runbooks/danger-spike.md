# Alarm: jump in Danger verdicts

**Means:** either a new scam wave (good to know) or a broken rule or genuine-site list (bad).

1. Read a sample of recent evidence: DynamoDB `JOB#…/EVIDENCE#…` items for jobs with verdict DANGER.
2. Are they one domain or brand? If it is a genuine site, add it to the genuine-site list
   (`domain/sites.py`) and deploy; old Danger results are dropped when the rules version changes.
3. If a rule change caused it: roll back the release (the rules version is saved with every verdict).
4. If it is a real wave: tell partners and consider a public warning.
