"""Tests for core.optimizer (plan.md section 10)."""
from __future__ import annotations

from core.optimizer import Run, eligible_runs


def test_eligible_runs_are_maximal_contiguous_blocks_above_strike():
    # strike 40: hours(0-based) 1,2 and 4 and 6,7,8 are > 40
    lmps = [30, 50, 70, 40, 45, 20, 60, 65, 62, 10]
    runs = eligible_runs(lmps, 40)
    assert runs == [Run(1, 2), Run(4, 4), Run(6, 8)]


def test_run_length():
    assert Run(6, 8).length == 3


def test_no_eligible_runs_when_nothing_clears_strike():
    assert eligible_runs([10, 20, 30], 40) == []


def test_trailing_run_reaches_end_of_day():
    assert eligible_runs([10, 50, 60], 40) == [Run(1, 2)]


# --- Task 2: optimize guards ------------------------------------------------
from core.optimizer import OptimizerResult, optimize  # noqa: E402


def _opt(lmps, **kw):
    base = dict(
        lmp_strike=40, esa=60, lcoe=30, prime_power=10, mode="multi",
        min_run=1, max_run=24, startup_cost=0.0, fuel_cap=1_000_000.0,
    )
    base.update(kw)
    return optimize(lmps, **base)


def test_no_positive_margin_dispatches_nothing():
    # esa <= lcoe -> m <= 0
    r = _opt([50, 60, 70], esa=30, lcoe=30)
    assert r.dispatched_hours == 0
    assert r.starts == 0
    assert r.net_profit == 0.0
    assert r.dispatched_mask == [False, False, False]
    assert all(reason == "no positive margin" for _, reason in r.skipped)


def test_zero_fuel_budget_dispatches_nothing():
    # fuel_cap < BL (BL = 10*0.75 = 7.5) -> H_max = 0
    r = _opt([50, 60, 70], fuel_cap=5.0)
    assert r.dispatched_hours == 0
    assert all(reason == "no fuel budget" for _, reason in r.skipped)


def test_no_eligible_hours_dispatches_nothing():
    r = _opt([10, 20, 30])
    assert r.dispatched_hours == 0
    assert r.skipped == []  # no eligible runs to report
    assert r.margin_per_hour == (60 - 30) * 7.5
