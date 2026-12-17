"""How long to trust an old result (section 6)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from redflagged.domain.items import ItemKind
from redflagged.domain.verdict import RULES_VERSION, Verdict

HOUR = 3600
DAY = 24 * HOUR

JOB_TTL = 7 * DAY
UPDATE_SEEN_TTL = 2 * DAY
NUMBER_REPORT_TTL = 90 * DAY
INCOMING_BLOB_TTL = DAY
VIDEO_TTL = 7 * DAY


def result_ttl(verdict: Verdict, kind: ItemKind) -> int:
    """Seconds to keep a verdict. 0 means do not keep it."""
    if verdict is Verdict.NOT_SURE:
        return 0  # try again next time
    if verdict is Verdict.DANGER:
        return 30 * DAY  # genuine sites can be hacked, then cleaned
    if kind in (ItemKind.LINK, ItemKind.TEXT):
        return HOUR  # a page can change after we look
    return 7 * DAY  # a file cannot change, but our checks improve


def is_still_valid(saved: Mapping[str, Any], now: float, model_version: str) -> bool:
    """Ignore an old result if it expired or if the rules or the model have changed since."""
    if saved.get("rules_version") != RULES_VERSION:
        return False
    if saved.get("model_version") != model_version:
        return False
    expires_at = saved.get("expires_at")
    return isinstance(expires_at, (int, float)) and expires_at > now
