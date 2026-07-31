"""Dispatch optimizer for v2 (plan.md section 10). Pure logic, no Streamlit.

Applies operating limits (min/max run, startup cost, fuel cap) to v1's hourly
DA LMP series and selects the schedule that maximizes profit net of startup.
See docs/superpowers/specs/2026-07-30-dispatch-optimizer-design.md.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from math import floor

from core.metrics import building_load

# Skip-reason taxonomy (fixed strings)
BELOW_MIN_RUN = "run shorter than Min run"
CAPPED_MAX_RUN = "capped by Max run"
FUEL_EXHAUSTED = "fuel budget exhausted"
NO_CLEAR_STARTUP = "didn't clear startup cost"
NOT_SELECTED_SINGLE = "not selected (single-window mode)"
NO_MARGIN = "no positive margin"
NO_FUEL = "no fuel budget"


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


@dataclass(frozen=True)
class OptimizerResult:
    net_profit: float
    gross_profit: float
    dispatched_hours: int
    starts: int
    fuel_used: float
    fuel_cap: float
    margin_per_hour: float
    dispatched_mask: list[bool]
    runs: list[Run]                 # selected (possibly truncated) runs
    skipped: list[tuple[Run, str]]  # eligible runs not (fully) dispatched + reason


def optimize(
    lmps: Sequence[float],
    *,
    lmp_strike: float,
    esa: float,
    lcoe: float,
    prime_power: float,
    mode: str,
    min_run: int,
    max_run: int,
    startup_cost: float,
    fuel_cap: float,
) -> OptimizerResult:
    """Profit-maximizing dispatch schedule under operating limits."""
    n = len(lmps)
    bl = building_load(prime_power)
    m = (esa - lcoe) * bl
    runs = eligible_runs(lmps, lmp_strike)
    h_max = floor(fuel_cap / bl) if bl > 0 else 0

    def nothing(reason_for_all: str | None = None) -> OptimizerResult:
        skipped = [
            (r, reason_for_all or (BELOW_MIN_RUN if r.length < min_run else NO_CLEAR_STARTUP))
            for r in runs
        ]
        return OptimizerResult(
            net_profit=0.0, gross_profit=0.0, dispatched_hours=0, starts=0,
            fuel_used=0.0, fuel_cap=fuel_cap, margin_per_hour=m,
            dispatched_mask=[False] * n, runs=[], skipped=skipped,
        )

    if m <= 0:
        return nothing(NO_MARGIN)
    if h_max <= 0:
        return nothing(NO_FUEL)

    usable = [min(r.length, max_run) for r in runs]
    candidates = [i for i, r in enumerate(runs) if usable[i] >= min_run]
    if not candidates:
        return nothing()

    if mode == "single":
        dispatch = _select_single(usable, candidates, m, min_run, startup_cost, h_max)
    else:
        dispatch = _select_multi(usable, candidates, m, min_run, startup_cost, h_max)

    if not dispatch:
        return nothing()

    return _assemble(n, runs, usable, dispatch, m, bl, fuel_cap, mode, min_run, h_max, startup_cost)


def _select_single(usable, candidates, m, min_run, startup, h_max):
    return []  # implemented in Task 3


def _select_multi(usable, candidates, m, min_run, startup, h_max):
    return []  # implemented in Task 4


def _assemble(n, runs, usable, dispatch, m, bl, fuel_cap, mode, min_run, h_max, startup):
    raise NotImplementedError  # implemented in Task 3
