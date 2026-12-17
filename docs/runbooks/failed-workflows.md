# Alarm: manager executions failed or timed out

**Means:** a job reached `FinishFailed` or the 15-minute limit. Its users may have no answer.

1. Step Functions console → `redflagged-<stage>` → filter *Failed* / *Timed out*.
2. Open the execution: the failing state shows the error (input data is not logged on purpose).
3. `Finish` failed: check the finish function logs (DynamoDB, Telegram, Bedrock/Polly errors).
   Bedrock and Polly failures should never fail a job; if they do, that is a bug.
4. Users waiting on a failed job: their item is not remembered, so sending it again starts a new job.
