"""Group-aware train/validation/test split.

Scam messages are forwarded with tiny edits (a different link, amount or name). If one copy lands
in training and another in test, the test score is inflated. We group near-identical messages by
MinHash over word shingles (with numbers and links masked) and keep each group in one split.
Pure Python, no dependencies.
"""

from __future__ import annotations

import hashlib
import random
import re
import unicodedata
from collections.abc import Sequence

_NUM = re.compile(r"\d+")
_URL = re.compile(r"(?i)(https?://\S+|www\.\S+)")
_WORD = re.compile(r"[\w\u0900-\u0a7f]+")


def canonical(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = _URL.sub(" URL ", text)
    text = _NUM.sub("0", text)
    return " ".join(_WORD.findall(text))


def shingles(text: str, k: int = 3) -> set[str]:
    words = canonical(text).split()
    if len(words) < k:
        return {" ".join(words)} if words else {""}
    return {" ".join(words[i : i + k]) for i in range(len(words) - k + 1)}


def minhash(items: set[str], num_perm: int = 64) -> tuple[int, ...]:
    return tuple(
        min(
            int.from_bytes(hashlib.blake2b(f"{seed}:{s}".encode(), digest_size=8).digest(), "big")
            for s in items
        )
        for seed in range(num_perm)
    )


def estimated_jaccard(a: Sequence[int], b: Sequence[int]) -> float:
    return sum(x == y for x, y in zip(a, b, strict=True)) / len(a)


def group_near_duplicates(texts: Sequence[str], threshold: float = 0.6, bands: int = 16) -> list[int]:
    """Group id per text. LSH banding finds candidate pairs; union-find joins those above threshold."""
    sigs = [minhash(shingles(t)) for t in texts]
    parent = list(range(len(texts)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    rows = len(sigs[0]) // bands if sigs else 0
    for band in range(bands):
        buckets: dict[tuple[int, ...], list[int]] = {}
        for i, sig in enumerate(sigs):
            buckets.setdefault(sig[band * rows : (band + 1) * rows], []).append(i)
        for members in buckets.values():
            for j in members[1:]:
                if estimated_jaccard(sigs[members[0]], sigs[j]) >= threshold:
                    parent[find(j)] = find(members[0])
    return [find(i) for i in range(len(texts))]


def split_groups(
    texts: Sequence[str], fractions: tuple[float, float, float] = (0.8, 0.1, 0.1), seed: int = 13
) -> list[str]:
    """Assign "train" / "validation" / "test" to each text, never splitting a group."""
    groups = group_near_duplicates(texts)
    unique = sorted(set(groups))
    random.Random(seed).shuffle(unique)
    n = len(unique)
    cut1 = round(n * fractions[0])
    cut2 = cut1 + round(n * fractions[1])
    names = {g: ("train" if i < cut1 else "validation" if i < cut2 else "test") for i, g in enumerate(unique)}
    return [names[g] for g in groups]
