"""Lead score from stored signals (research R1). Pure: no database access."""

from collections.abc import Iterable
from dataclasses import dataclass, field

from friction.models import Signal

# Codes in one group describe the same problem: only the highest severity counts.
OVERLAP_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"no_contact_or_booking", "no_online_booking"}),
)


@dataclass
class Scored:
    score: int = 0
    signals: list[Signal] = field(default_factory=list)  # contributing, in draft order

    @property
    def codes(self) -> list[str]:
        return [s.code for s in self.signals]


def _group(code: str) -> frozenset[str] | str:
    for group in OVERLAP_GROUPS:
        if code in group:
            return group
    return code


def score_signals(signals: Iterable[Signal]) -> Scored:
    """Sum of severities, one signal per overlap group; ordered by severity desc, then code."""
    best: dict[frozenset[str] | str, Signal] = {}
    for sig in signals:
        key = _group(sig.code)
        cur = best.get(key)
        if cur is None or (sig.severity, cur.code) > (cur.severity, sig.code):
            best[key] = sig
    kept = sorted(best.values(), key=lambda s: (-s.severity, s.code))
    return Scored(sum(s.severity for s in kept), kept)
