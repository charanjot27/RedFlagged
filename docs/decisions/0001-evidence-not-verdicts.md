# 0001: Checks return evidence; one rule function decides

**Status:** accepted

**Context.** Fourteen components, several models, an LLM. If each could say "safe" or "danger",
one weak or manipulated component could decide for everyone, and changing a threshold would mean
rebuilding a check.

**Decision.** Every check returns `CheckResult` with graded evidence (PROOF / STRONG / CLUE).
`decide()` in `domain/verdict.py` is the only place a verdict is made. Bedrock only rewrites the
reasons, and `explanation_is_acceptable()` rejects any wording that says "safe", adds a link or
talks like another verdict. The rules version is saved with every result, and old results are
ignored when it changes.

**Consequences.** Rules can change without touching checks. Prompt injection in a message cannot
change the verdict. A new check must pick a new `CheckName` and follow docs/contract.md.
