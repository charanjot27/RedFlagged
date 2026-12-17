"""Fine-tune MuRIL (google/muril-base-cased) for the eight message labels.

    python -m models.muril.train --data models/data/messages.csv --out build/muril

Input CSV columns: text,label,language,source,licence (see models/data/README.md).
Outputs: the model and tokenizer, thresholds.json (per-label threshold set on validation data),
metrics.json (per language and label, on the held-out test split) and model_version.txt.

Needs the "ml" extra (transformers, torch, datasets, scikit-learn) and ideally a GPU
(for example a SageMaker training job on ml.g5.xlarge).
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
from pathlib import Path

import numpy as np

from models.muril.dedup_split import split_groups

LABELS = ["normal", "bank_kyc", "prize", "job", "threat", "delivery", "family_emergency", "other_scam"]
BASE_MODEL = "google/muril-base-cased"
ALLOWED_LICENCES = {"cc0", "cc-by", "cc-by-4.0", "mit", "apache-2.0", "own", "consented"}


def read_rows(path: Path, allow_research_only: bool) -> list[dict[str, str]]:
    rows = []
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["label"] not in LABELS:
                raise SystemExit(f"unknown label {row['label']!r}")
            licence = row.get("licence", "").strip().lower()
            if licence not in ALLOWED_LICENCES and not allow_research_only:
                raise SystemExit(
                    f"row from {row.get('source')!r} has licence {licence!r}: "
                    "not cleared for commercial use. Pass --allow-research-only for experiments only."
                )
            rows.append(row)
    return rows


def best_threshold(scores: np.ndarray, truth: np.ndarray, max_false_alarm: float) -> float:
    """Lowest threshold whose false-alarm rate on validation stays under ``max_false_alarm``."""
    negatives = max(1, int((~truth).sum()))
    for t in np.linspace(0.3, 0.99, 70):
        if ((scores >= t) & ~truth).sum() / negatives <= max_false_alarm:
            return float(round(t, 3))
    return 0.99


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--max-false-alarm", type=float, default=0.01)
    parser.add_argument("--allow-research-only", action="store_true")
    args = parser.parse_args()

    import torch
    from datasets import Dataset
    from transformers import (
        AutoModelForSequenceClassification,
        AutoTokenizer,
        Trainer,
        TrainingArguments,
    )

    from models.muril.evaluate import metrics_by_language

    rows = read_rows(args.data, args.allow_research_only)
    splits = split_groups([r["text"] for r in rows])
    label_id = {label: i for i, label in enumerate(LABELS)}
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)

    def to_dataset(name: str) -> tuple[Dataset, list[dict[str, str]]]:
        chosen = [r for r, s in zip(rows, splits, strict=True) if s == name]
        ds = Dataset.from_dict(
            {"text": [r["text"] for r in chosen], "label": [label_id[r["label"]] for r in chosen]}
        )
        return ds.map(lambda b: tokenizer(b["text"], truncation=True, max_length=160), batched=True), chosen

    train_ds, _ = to_dataset("train")
    val_ds, val_rows = to_dataset("validation")
    test_ds, test_rows = to_dataset("test")

    model = AutoModelForSequenceClassification.from_pretrained(
        BASE_MODEL, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)), label2id=label_id
    )
    trainer = Trainer(
        model=model,
        args=TrainingArguments(
            output_dir=str(args.out / "checkpoints"),
            num_train_epochs=args.epochs,
            per_device_train_batch_size=args.batch_size,
            learning_rate=3e-5,
            weight_decay=0.01,
            eval_strategy="epoch",
            save_strategy="epoch",
            load_best_model_at_end=True,
            seed=13,
        ),
        train_dataset=train_ds,
        eval_dataset=val_ds,
        tokenizer=tokenizer,
    )
    trainer.train()

    def probabilities(ds: Dataset) -> np.ndarray:
        logits = trainer.predict(ds).predictions
        return torch.softmax(torch.tensor(logits), dim=-1).numpy()

    val_p = probabilities(val_ds)
    thresholds = {
        label: best_threshold(
            val_p[:, i], np.array([r["label"] == label for r in val_rows]), args.max_false_alarm
        )
        for i, label in enumerate(LABELS)
        if label != "normal"
    }
    test_p = probabilities(test_ds)
    metrics = metrics_by_language(test_rows, test_p, LABELS, thresholds)

    args.out.mkdir(parents=True, exist_ok=True)
    trainer.save_model(str(args.out / "model"))
    tokenizer.save_pretrained(str(args.out / "model"))
    (args.out / "thresholds.json").write_text(json.dumps(thresholds, indent=2))
    (args.out / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False))
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    (args.out / "model_version.txt").write_text(f"muril-{commit or 'local'}\n")
    print(json.dumps(metrics["overall"], indent=2))


if __name__ == "__main__":
    main()
