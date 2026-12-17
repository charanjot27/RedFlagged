"""Measure a message model per language and per label, and block a release that gets worse.

    python -m models.muril.evaluate --predictions preds.csv --baseline models/baseline_metrics.json

Predictions CSV: text,label,language plus one score column per label. Exit code 1 if any
language's recall drops, or its false-alarm rate rises, by more than --tolerance compared with
the baseline metrics file. False alarms count as much as misses.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

LABELS = ["normal", "bank_kyc", "prize", "job", "threat", "delivery", "family_emergency", "other_scam"]


def _rates(flagged: np.ndarray, scam: np.ndarray) -> dict[str, float]:
    tp = int((flagged & scam).sum())
    fp = int((flagged & ~scam).sum())
    fn = int((~flagged & scam).sum())
    tn = int((~flagged & ~scam).sum())
    return {
        "count": len(scam),
        "precision": round(tp / (tp + fp), 4) if tp + fp else 0.0,
        "recall": round(tp / (tp + fn), 4) if tp + fn else 0.0,
        "false_alarm_rate": round(fp / (fp + tn), 4) if fp + tn else 0.0,
    }


def metrics_by_language(
    rows: Sequence[Mapping[str, str]],
    probs: np.ndarray,
    labels: Sequence[str],
    thresholds: Mapping[str, float],
) -> dict[str, Any]:
    """Scam-vs-normal metrics overall and per language, plus per-label recall."""
    idx = {label: i for i, label in enumerate(labels)}
    flagged = np.zeros(len(rows), dtype=bool)
    for label, t in thresholds.items():
        flagged |= probs[:, idx[label]] >= t
    scam = np.array([r["label"] != "normal" for r in rows])
    out: dict[str, Any] = {"overall": _rates(flagged, scam), "languages": {}, "labels": {}}
    for language in sorted({r["language"] for r in rows}):
        mask = np.array([r["language"] == language for r in rows])
        out["languages"][language] = _rates(flagged[mask], scam[mask])
    for label in labels:
        if label == "normal":
            continue
        mask = np.array([r["label"] == label for r in rows])
        if mask.any():
            out["labels"][label] = {"count": int(mask.sum()), "recall": round(float(flagged[mask].mean()), 4)}
    return out


def regressions(current: Mapping[str, Any], baseline: Mapping[str, Any], tolerance: float) -> list[str]:
    problems = []
    for language, base in baseline.get("languages", {}).items():
        now = current.get("languages", {}).get(language)
        if now is None:
            problems.append(f"{language}: no test data")
            continue
        if now["recall"] < base["recall"] - tolerance:
            problems.append(f"{language}: recall {now['recall']} < {base['recall']}")
        if now["false_alarm_rate"] > base["false_alarm_rate"] + tolerance:
            problems.append(
                f"{language}: false alarms {now['false_alarm_rate']} > {base['false_alarm_rate']}"
            )
    return problems


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--thresholds", type=Path, required=True)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--tolerance", type=float, default=0.01)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    with args.predictions.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    probs = np.array([[float(r[label]) for label in LABELS] for r in rows])
    thresholds = json.loads(args.thresholds.read_text())
    metrics = metrics_by_language(rows, probs, LABELS, thresholds)
    if args.out:
        args.out.write_text(json.dumps(metrics, indent=2))
    print(json.dumps(metrics, indent=2))
    if args.baseline:
        problems = regressions(metrics, json.loads(args.baseline.read_text()), args.tolerance)
        if problems:
            print("BLOCKED: the new model is worse in:\n  " + "\n  ".join(problems), file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
