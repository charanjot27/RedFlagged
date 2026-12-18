# Model card: Red Flagged message model

**Status: not trained yet.** Production currently uses `HeuristicTextModel` (`heuristic-1`), a
transparent keyword-and-pattern baseline. Its quality on real messages has **not** been measured.

## Intended use
Score a forwarded message for eight labels: normal, bank or KYC, prize, job, threat, delivery,
family emergency, other scam. A score above the tested threshold is STRONG evidence; it never
decides a verdict alone (`domain/verdict.py`).

## Planned model
- Base: `google/muril-base-cased` (Apache-2.0), fine-tuned with `models/muril/train.py`.
- Languages: Hindi, English, Punjabi, Hinglish (romanised Hindi).
- Split: near-duplicate groups (MinHash) never cross train / validation / test.
- Thresholds: chosen on validation data for at most 1% false alarms per label. Raw scores are
  not probabilities.

## Data
- Only rows whose licence allows commercial use are accepted by `train.py` (see
  `models/data/README.md`). Some public SMS-spam datasets are research-only: check again before
  selling.
- User messages are **never** used for training without separate, explicit permission.
- `models/data/sample_messages.csv` is ~60 hand-written synthetic examples for tests only. It is
  far too small for any accuracy claim.

## Evaluation (to fill in after training)
| Language | Count | Recall | False-alarm rate |
| --- | --- | --- | --- |
| hi | | | |
| en | | | |
| pa | | | |
| hinglish | | | |

A new model is blocked (`evaluate.py` exits 1) if it is worse in any language.

## Known limits
- New scam scripts appear every week; retrain and re-measure regularly.
- Code-mixed and misspelled text is hard; Punjabi data is scarce.
- Genuine bank alerts share words with scams; the OTP rule looks for *requests*, not mentions.
