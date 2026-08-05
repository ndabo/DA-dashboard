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
    """Pick the single candidate run with the highest positive net."""
    best_i, best_net = None, 0.0
    for i in candidates:
        hours = min(usable[i], h_max)
        if hours < min_run:
            continue  # fuel budget can't cover this run's min run
        net = m * hours - startup
        if net > best_net:  # strict -> earliest wins ties (candidates are time-ordered)
            best_net, best_i = net, i
    if best_i is None:
        return []
    return [(best_i, min(usable[best_i], h_max))]


def _select_multi(usable, candidates, m, min_run, startup, h_max):
    """Exhaustive: the subset of candidate runs with the highest net profit."""
    best_net, best_subset = 0.0, ()  # empty subset -> net 0 baseline
    for k in range(1, len(candidates) + 1):
        for subset in combinations(candidates, k):  # k asc, lexicographic -> fewest starts, earliest wins ties
            if min_run * k > h_max:
                continue  # cannot give every run its min run within the fuel budget
            dispatched = min(sum(usable[i] for i in subset), h_max)
            net = m * dispatched - k * startup
            if net > best_net:
                best_net, best_subset = net, subset
    if not best_subset:
        return []
    return _allocate(best_subset, usable, h_max, min_run)


def _allocate(subset, usable, h_max, min_run):
    """Give each run its min run, then top up earliest-first up to usable."""
    subset = sorted(subset)
    total = min(sum(usable[i] for i in subset), h_max)
    hours = {i: min_run for i in subset}
    remaining = total - min_run * len(subset)
    for i in subset:
        add = min(usable[i] - min_run, remaining)
        hours[i] += add
        remaining -= add
        if remaining <= 0:
            break
    return [(i, hours[i]) for i in subset]


def _assemble(n, runs, usable, dispatch, m, bl, fuel_cap, mode, min_run, h_max, startup):
    hours_by_i = dict(dispatch)
    mask = [False] * n
    selected: list[Run] = []
    for i, h in dispatch:
        r = runs[i]
        for j in range(r.start, r.start + h):
            mask[j] = True
        selected.append(Run(r.start, r.start + h - 1))

    dispatched_hours = sum(h for _, h in dispatch)
    starts = len(dispatch)
    gross = m * dispatched_hours
    net = gross - starts * startup
    fuel_used = dispatched_hours * bl
    fuel_full = dispatched_hours >= h_max

    skipped: list[tuple[Run, str]] = []
    for i, r in enumerate(runs):
        h = hours_by_i.get(i, 0)
        if h == 0:
            if r.length < min_run:
                skipped.append((r, BELOW_MIN_RUN))
            elif mode == "single":
                skipped.append((r, NOT_SELECTED_SINGLE))
            elif fuel_full:
                skipped.append((r, FUEL_EXHAUSTED))
            else:
                skipped.append((r, NO_CLEAR_STARTUP))
        elif h < r.length:
            leftover = Run(r.start + h, r.end)
            reason = CAPPED_MAX_RUN if h == usable[i] else FUEL_EXHAUSTED
            skipped.append((leftover, reason))

    return OptimizerResult(
        net_profit=net, gross_profit=gross, dispatched_hours=dispatched_hours,
        starts=starts, fuel_used=fuel_used, fuel_cap=fuel_cap, margin_per_hour=m,
        dispatched_mask=mask, runs=selected, skipped=skipped,
    )
