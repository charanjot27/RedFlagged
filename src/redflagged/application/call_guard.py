"""Component 1: live call warnings, from finished sentences of a call on speaker.

The state is plain JSON (stored per WebSocket connection) holding only the text of the last
``window_seconds``. Audio never reaches this code and nothing older than the window is kept.

Warn on: a request for an OTP or PIN; an arrest threat together with a money demand; or two high
model scores in a row. The word "OTP" alone never warns ("Never share your OTP" is good advice).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Literal

from redflagged.application.ports import TextModel
from redflagged.application.text_signals import asks_for_secret, demands_money, threatens_arrest

log = logging.getLogger(__name__)

Level = Literal["WARN", "WATCH", "OK"]
MAX_SENTENCE_CHARS = 500


@dataclass(frozen=True)
class CallAlert:
    level: Level
    reason: str
    labels: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"level": self.level, "reason": self.reason, "labels": dict(self.labels)}


@dataclass
class CallGuard:
    model: TextModel | None = None
    window_seconds: float = 30
    high: float = 0.75

    def on_sentence(
        self, state: dict[str, Any], sentence: str, ts: float
    ) -> tuple[dict[str, Any], CallAlert]:
        sentence = (sentence or "").strip()[:MAX_SENTENCE_CHARS]
        window = [
            (float(t), str(s)) for t, s in state.get("window", []) if ts - float(t) <= self.window_seconds
        ]
        if sentence:
            window.append((ts, sentence))
        consecutive = int(state.get("consecutive_high", 0))
        new_state: dict[str, Any] = {"window": [[t, s] for t, s in window], "consecutive_high": consecutive}
        if not sentence:
            return new_state, CallAlert("OK", "")

        recent = " ".join(s for _, s in window)
        secret = asks_for_secret(sentence)
        if secret is not None:
            new_state["consecutive_high"] = consecutive + 1
            return new_state, CallAlert("WARN", f"The caller is asking for your {secret}. Do not tell it.")
        if threatens_arrest(recent) and demands_money(recent):
            return new_state, CallAlert(
                "WARN", "The caller threatens arrest and asks for money. This is a scam pattern."
            )

        labels = self._score(sentence)
        top = max((v for k, v in labels.items() if k != "normal"), default=0.0)
        if top >= self.high:
            consecutive += 1
            new_state["consecutive_high"] = consecutive
            if consecutive >= 2:
                return new_state, CallAlert("WARN", "This call sounds like a scam.", labels)
            return new_state, CallAlert("WATCH", "Be careful: this sounds suspicious.", labels)
        new_state["consecutive_high"] = 0
        if threatens_arrest(recent) or demands_money(recent):
            return new_state, CallAlert("WATCH", "Be careful: do not pay or share anything yet.", labels)
        return new_state, CallAlert("OK", "", labels)

    def _score(self, sentence: str) -> dict[str, float]:
        if self.model is None:
            return {}
        try:
            return self.model.score(sentence)
        except Exception:
            log.exception("call model failed; rules still run")
            return {}
