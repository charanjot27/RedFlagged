# Alarm: dispatcher p95 over 5 seconds

Targets: known item under 2 s, message check under 5 s.

1. X-Ray → dispatcher traces: which call is slow (DynamoDB, Telegram `getFile`, S3 put)?
2. Large files dominate: the 20 MB Telegram limit is the ceiling.
3. Cold starts: consider provisioned concurrency for the dispatcher at peak hours.
