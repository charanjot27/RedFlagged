# Check result contract (schema_version 1)

Every check returns the same JSON. Checks return **evidence**, never a verdict.

```json
{
  "schema_version": 1,
  "job_id": "job_123",
  "check": "link",
  "completed": true,
  "evidence": [
    {"strength": "PROOF", "reason": "The page sent the fake OTP to another website", "details": {"host": "x.example"}}
  ],
  "video_key": "evidence/job_123.mp4",
  "duration_ms": 6500,
  "artifacts": {"diff": "evidence/job_123-diff.png"},
  "error": null
}
```

| Field | Rule |
|---|---|
| `check` | One independent signal source: `message`, `news`, `link`, `link_domain`, `app_permissions`, `app_disguise`, `cheapfake`, `morph`, `deepfake`, `tool`, `tool_text`. Two STRONG signals must come from two different names. |
| `completed` | Exactly `true` only if the check ran to the end. Anything else counts as a failed check, which makes the answer "Not sure". |
| `evidence[].strength` | `PROOF` (we watched it do harm), `STRONG` (tested signal above threshold), `CLUE` (weak, never decides alone). A failed check may only carry CLUEs; others are dropped. |
| `video_key`, `artifacts` | Keys in the evidence bucket. Never URLs. |

Parsing is defensive (`CheckResult.from_dict`): an unknown version, a malformed field or an unknown
strength becomes a failed check, never a clean result.

## Rules (`domain/verdict.py`)

* Any PROOF, or STRONG from two different checks → **DANGER**
* Any other evidence, any failed check, or no checks at all → **NOT_SURE**
* Otherwise → **NOTHING_BAD_FOUND** (never "safe")
