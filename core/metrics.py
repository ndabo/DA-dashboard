"""Dispatch set, exposure, savings, revenue, cost, and profit.

Pure functions over an hourly DA LMP series and the sidebar inputs. Full
implementation with unit tests lands in Phase 3 (plan.md §5). Stubs here so
the app scaffold imports cleanly.
"""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Sequence

import config


@dataclass(frozen=True)
class Results:
    """All figures rendered by the UI (plan.md §5-6)."""

    hours: int
    exposure: float | None      # $/MWh, None when hours == 0
    savings: float | None       # $/MWh rate, None when hours == 0
    revenue: float              # $
    cost: float                 # $
    spread: float               # $/MWh
    profit: float               # $


def building_load(prime_power: float) -> float:
    """Building Load = Prime Power * factor (hardcoded per spec v1)."""
    return prime_power * config.BUILDING_LOAD_FACTOR


def compute(
    da_lmps: Sequence[float],
    lmp_strike: float,
    esa_strike: float,
    lcoe_strike: float,
    prime_power: float,
) -> Results:
    """Compute all figures from the hourly series and inputs.

    Dispatch set D = { i : P_i > L }; see plan.md §5 for every formula and
    the Hours == 0 / partial-day / DST edge cases.
    """
    bl = building_load(prime_power)
    spread = esa_strike - lcoe_strike  # $/MWh rate, defined regardless of hours

    dispatched = [p for p in da_lmps if p > lmp_strike]
    hours = len(dispatched)

    if hours == 0:
        # No hour above strike: exposure/savings undefined; dollars are 0.
        return Results(
            hours=0,
            exposure=None,
            savings=None,
            revenue=0.0,
            cost=0.0,
            spread=spread,
            profit=0.0,
        )

    exposure = sum(dispatched) / hours  # $/MWh
    return Results(
        hours=hours,
        exposure=exposure,
        savings=exposure - lmp_strike,          # $/MWh rate
        revenue=esa_strike * hours * bl,        # $
        cost=lcoe_strike * hours * bl,          # $
        spread=spread,                          # $/MWh
        profit=spread * hours * bl,             # $
    )
