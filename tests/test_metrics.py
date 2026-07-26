"""Tests for core.metrics.compute (plan.md §5 formulas + edge cases)."""
from __future__ import annotations

import math

from core.metrics import Results, compute

# Shared inputs: prime_power=10 -> Building Load = 7.5 MW (0.75 factor).
E, LCOE, PRIME = 60, 30, 10
BL = 7.5


def _compute(lmps, lmp_strike=40, esa=E, lcoe=LCOE, prime=PRIME) -> Results:
    return compute(lmps, lmp_strike, esa, lcoe, prime)


def test_dispatch_set_is_strictly_greater_than_strike():
    # 40 == strike is NOT dispatched; only values strictly above 40.
    r = _compute([30, 50, 70, 40, 80], lmp_strike=40)
    assert r.hours == 3  # 50, 70, 80


def test_exposure_is_mean_of_dispatched_hours():
    r = _compute([50, 70, 80], lmp_strike=40)
    assert r.exposure == (50 + 70 + 80) / 3


def test_savings_is_exposure_minus_strike():
    r = _compute([50, 70], lmp_strike=40)
    assert r.savings == 60.0 - 40.0  # exposure 60 - strike 40


def test_revenue_cost_profit_use_hours_and_building_load():
    r = _compute([50, 70, 80], lmp_strike=40)  # hours = 3
    assert r.revenue == E * 3 * BL      # 1350
    assert r.cost == LCOE * 3 * BL      # 675
    assert r.spread == E - LCOE         # 30
    assert r.profit == (E - LCOE) * 3 * BL  # 675


def test_profit_equals_revenue_minus_cost():
    r = _compute([50, 70, 80, 45], lmp_strike=40)
    assert math.isclose(r.profit, r.revenue - r.cost)


def test_zero_dispatch_hours_when_all_at_or_below_strike():
    r = _compute([10, 20, 40], lmp_strike=40)
    assert r.hours == 0
    assert r.exposure is None       # undefined, not 0
    assert r.savings is None
    assert r.revenue == 0
    assert r.cost == 0
    assert r.profit == 0
    assert r.spread == E - LCOE      # spread is a rate, still defined


def test_empty_series_behaves_like_zero_hours():
    r = _compute([], lmp_strike=40)
    assert r.hours == 0
    assert r.exposure is None
    assert r.profit == 0


def test_partial_day_uses_only_hours_present():
    # Only 3 hours of data; two dispatch. Nothing assumes a full 24.
    r = _compute([50, 30, 70], lmp_strike=40)
    assert r.hours == 2
    assert r.exposure == (50 + 70) / 2


def test_full_hand_computed_example():
    r = _compute([30, 50, 70, 40, 40, 80], lmp_strike=40)
    assert r.hours == 3
    assert math.isclose(r.exposure, 200 / 3)
    assert math.isclose(r.savings, 200 / 3 - 40)
    assert r.revenue == 1350.0
    assert r.cost == 675.0
    assert r.profit == 675.0
