# 0003: Keyed fingerprints for links, messages and numbers

**Status:** accepted

**Context.** Memory answers repeated items at once. A plain SHA-256 of a short message or a phone
number can be reversed by guessing.

**Decision.** Links (cleaned of tracking codes only), messages (Unicode-normalised) and phone
numbers use HMAC-SHA256 with a key held in Secrets Manager (`fingerprint_key`). Files use
SHA-256 of their bytes. A Danger verdict is never reused for a *near* photo match without
running the check again.

**Consequences.** Rotating the key empties the cache (acceptable). Logs and the table never hold
message text or numbers.
