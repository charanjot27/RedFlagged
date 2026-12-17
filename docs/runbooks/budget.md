# Alert: spending passed 25% / 50% / 80% of the monthly budget

1. Cost Explorer by service. Usual suspects: always-on SageMaker endpoints, NAT gateways,
   Fargate minutes, Transcribe minutes.
2. Delete test endpoints. Lower `DailyBudgetChecks` or `ChecksPerHourPerUser` (stack parameters).
3. A flood from a few users: the per-user limit protects you; check API key usage for the paid API.
