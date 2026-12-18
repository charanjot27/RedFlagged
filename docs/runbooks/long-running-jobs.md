# Alarm: jobs or throwaway containers running too long (p95 over 5 minutes)

1. ECS console → sandbox cluster → running tasks older than 5 minutes: stop them.
2. Check Fargate capacity errors (`RESOURCE`, `CAPACITY`) in the manager history: these retry twice.
3. A page that never finishes loading: the sandbox has its own time limit; check `sandbox` logs.
4. Cap concurrency: lower `MaxConcurrency` in the Map state or Lambda reserved concurrency.
