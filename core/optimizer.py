"""Dispatch optimizer for v2 (plan.md section 10). Pure logic, no Streamlit.

Applies operating limits (min/max run, startup cost, fuel cap) to v1's hourly
DA LMP series and selects the schedule that maximizes profit net of startup.
See docs/superpowers/specs/2026-07-30-dispatch-optimizer-design.md.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from core.metrics import building_load


@dataclass(frozen=True)
class Run:
    """A maximal contiguous block of eligible hours (LMP > strike)."""

    start: int  # first hour index (0-based)
    end: int    # last hour index (inclusive)

    @property
    def length(self) -> int:
        return self.end - self.start + 1


def eligible_runs(lmps: Sequence[float], lmp_strike: float) -> list[Run]:
    """Maximal contiguous blocks where LMP > lmp_strike (strict, like v1)."""
    runs: list[Run] = []
    start: int | None = None
    for i, p in enumerate(lmps):
        if p > lmp_strike:
            if start is None:
                start = i
        elif start is not None:
            runs.append(Run(start, i - 1))
            start = None
    if start is not None:
        runs.append(Run(start, len(lmps) - 1))
    return runs
