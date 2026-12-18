# Alarm: messages in the dead-letter queue

**Means:** a Telegram update failed three times in the dispatcher. That user got no answer.

1. CloudWatch Logs → dispatcher function → search for `could not handle message` around the alarm time.
2. Common causes: Telegram unreachable (transient), DynamoDB throttling, a bug on an unusual message type.
3. Fix the cause, then redrive: SQS console → dead-letter queue → *Start DLQ redrive* to the work queue.
   Updates older than 2 days are ignored by the dedupe key only after it expires, so redrive is safe:
   an update already handled is skipped.
4. If a bug: add the update shape (with text removed) to `tests/unit/test_conversation.py`.
