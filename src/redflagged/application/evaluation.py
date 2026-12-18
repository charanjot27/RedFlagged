"""Scoring a labelled sample set (section 12): misses and false alarms count equally.

Each sample is either ``bad`` (a scam or fake) or ``genuine``. Rules of the product decide what
counts as a hit:

* bad -> DANGER is caught; NOT_SURE is a soft miss (the user was still warned not to trust it);
  NOTHING_BAD_FOUND is a hard miss, the worst outcome.
* genuine -> NOTHING_BAD_FOUND is right; NOT_SURE is a soft false alarm; DANGER is a hard false alarm.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from redflagged.domain.verdict import Verdict

LABELS = ("bad", "genuine")


@dataclass(frozen=True)
class Scored:
    group: str  # e.g. "text/hi"
    label: str  # "bad" | "genuine"
    verdict: Verdict


@dataclass
class GroupStats:
    bad: int = 0
    caught: int = 0
    soft_miss: int = 0
    hard_miss: int = 0
    genuine: int = 0
    clear: int = 0
    soft_false_alarm: int = 0
    hard_false_alarm: int = 0
    errors: int = 0

    def add(self, label: str, verdict: Verdict) -> None:
        if label == "bad":
            self.bad += 1
            if verdict is Verdict.DANGER:
                self.caught += 1
            elif verdict is Verdict.NOT_SURE:
                self.soft_miss += 1
            else:
                self.hard_miss += 1
        elif label == "genuine":
            self.genuine += 1
            if verdict is Verdict.NOTHING_BAD_FOUND:
                self.clear += 1
            elif verdict is Verdict.NOT_SURE:
                self.soft_false_alarm += 1
            else:
                self.hard_false_alarm += 1
        else:
            raise ValueError(f"label must be one of {LABELS}, not {label!r}")

    @property
    def catch_rate(self) -> float | None:
        return self.caught / self.bad if self.bad else None

    @property
    def hard_miss_rate(self) -> float | None:
        return self.hard_miss / self.bad if self.bad else None

    @property
    def hard_false_alarm_rate(self) -> float | None:
        return self.hard_false_alarm / self.genuine if self.genuine else None

    @property
    def any_false_alarm_rate(self) -> float | None:
        if not self.genuine:
            return None
        return (self.soft_false_alarm + self.hard_false_alarm) / self.genuine


@dataclass
class Report:
    groups: dict[str, GroupStats] = field(default_factory=lambda: defaultdict(GroupStats))
    total: GroupStats = field(default_factory=GroupStats)

    def failures(self, max_hard_miss: float, max_hard_false_alarm: float) -> list[str]:
        problems = []
        for name, g in sorted(self.groups.items()):
            if g.hard_miss_rate is not None and g.hard_miss_rate > max_hard_miss:
                problems.append(f"{name}: hard miss rate {g.hard_miss_rate:.0%} > {max_hard_miss:.0%}")
            if g.hard_false_alarm_rate is not None and g.hard_false_alarm_rate > max_hard_false_alarm:
                problems.append(
                    f"{name}: false alarm rate {g.hard_false_alarm_rate:.0%} > {max_hard_false_alarm:.0%}"
                )
            if g.errors:
                problems.append(f"{name}: {g.errors} sample(s) could not be checked")
        return problems

    def as_rows(self) -> list[dict[str, object]]:
        rows = []
        for name, g in [*sorted(self.groups.items()), ("ALL", self.total)]:
            rows.append(
                {
                    "group": name,
                    "bad": g.bad,
                    "caught": g.caught,
                    "soft_miss": g.soft_miss,
                    "hard_miss": g.hard_miss,
                    "genuine": g.genuine,
                    "clear": g.clear,
                    "soft_false_alarm": g.soft_false_alarm,
                    "hard_false_alarm": g.hard_false_alarm,
                    "errors": g.errors,
                }
            )
        return rows


def score(results: Iterable[Scored]) -> Report:
    report = Report()
    for r in results:
        report.groups[r.group].add(r.label, r.verdict)
        report.total.add(r.label, r.verdict)
    return report


def add_error(report: Report, group: str) -> None:
    report.groups[group].errors += 1
    report.total.errors += 1


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.0%}"


def render(report: Report) -> str:
    header = (
        f"{'group':<16}{'bad':>5}{'caught':>8}{'miss!':>7}"
        f"{'genuine':>9}{'f.alarm!':>10}{'unsure':>8}{'errors':>8}"
    )
    lines = [header, "-" * len(header)]
    for name, g in [*sorted(report.groups.items()), ("ALL", report.total)]:
        unsure = g.soft_miss + g.soft_false_alarm
        lines.append(
            f"{name:<16}{g.bad:>5}{_pct(g.catch_rate):>8}{_pct(g.hard_miss_rate):>7}"
            f"{g.genuine:>9}{_pct(g.hard_false_alarm_rate):>10}{unsure:>8}{g.errors:>8}"
        )
    lines.append("")
    lines.append("caught = bad items answered Danger. miss! = bad items answered 'Nothing bad found'.")
    lines.append("f.alarm! = genuine items answered Danger. unsure = answered 'Not sure'.")
    return "\n".join(lines)
