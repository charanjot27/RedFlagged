"""SageMaker inference handler for the fine-tuned MuRIL model.

Request:  {"inputs": "message text"}
Response: {"scores": {label: score}, "version": "..."}

Package model/, thresholds.json and model_version.txt with this file as code/inference.py.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def model_fn(model_dir: str) -> dict[str, Any]:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    root = Path(model_dir)
    path = root / "model" if (root / "model").exists() else root
    model = AutoModelForSequenceClassification.from_pretrained(str(path))
    model.eval()
    version_file = root / "model_version.txt"
    return {
        "model": model,
        "tokenizer": AutoTokenizer.from_pretrained(str(path)),
        "torch": torch,
        "version": version_file.read_text().strip() if version_file.exists() else "muril-unknown",
    }


def input_fn(body: bytes | str, content_type: str) -> str:
    if content_type != "application/json":
        raise ValueError(f"unsupported content type {content_type}")
    data = json.loads(body)
    text = data.get("inputs")
    if not isinstance(text, str):
        raise ValueError("inputs must be a string")
    return text[:2000]


def predict_fn(text: str, bundle: dict[str, Any]) -> dict[str, Any]:
    torch = bundle["torch"]
    encoded = bundle["tokenizer"](text, truncation=True, max_length=160, return_tensors="pt")
    with torch.no_grad():
        logits = bundle["model"](**encoded).logits[0]
    probs = torch.softmax(logits, dim=-1).tolist()
    labels = bundle["model"].config.id2label
    return {"scores": {labels[i]: round(p, 5) for i, p in enumerate(probs)}, "version": bundle["version"]}


def output_fn(prediction: dict[str, Any], accept: str) -> str:
    return json.dumps(prediction)
