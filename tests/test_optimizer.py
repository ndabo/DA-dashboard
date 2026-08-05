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


# --- Task 3: single-window selection ----------------------------------------
from core.optimizer import CAPPED_MAX_RUN, BELOW_MIN_RUN, NOT_SELECTED_SINGLE  # noqa: E402


def test_single_picks_the_more_profitable_run():
    # strike 40: run A = hours 1-2 (len 2), run B = hours 4-7 (len 4). Single picks B.
    lmps = [10, 50, 60, 10, 55, 65, 62, 58, 10]
    r = _opt(lmps, mode="single", startup_cost=0.0)
    assert r.starts == 1
    assert r.dispatched_hours == 4
    assert r.runs == [Run(4, 7)]
    assert r.dispatched_mask == [False, False, False, False, True, True, True, True, False]
    assert (Run(1, 2), NOT_SELECTED_SINGLE) in r.skipped


def test_single_caps_run_at_max_run_and_reports_leftover():
    lmps = [10, 50, 55, 60, 65, 70]  # one run hours 1-5 (len 5)
    r = _opt(lmps, mode="single", max_run=3, startup_cost=0.0)
    assert r.dispatched_hours == 3
    assert r.runs == [Run(1, 3)]
    assert (Run(4, 5), CAPPED_MAX_RUN) in r.skipped


def test_single_run_shorter_than_min_run_is_skipped():
    lmps = [10, 50, 60, 10]  # one run len 2
    r = _opt(lmps, mode="single", min_run=3)
    assert r.dispatched_hours == 0
    assert (Run(1, 2), BELOW_MIN_RUN) in r.skipped


def test_single_spike_that_cannot_clear_startup_is_skipped():
    # one 1-hour run, m = (60-30)*7.5 = 225; startup 1000 > 225 -> net negative -> skip
    lmps = [10, 50, 10]
    r = _opt(lmps, mode="single", startup_cost=1000.0)
    assert r.dispatched_hours == 0
    assert r.net_profit == 0.0


def test_single_accounting_and_fuel():
    lmps = [10, 50, 60, 62, 10]  # run hours 1-3 (len 3)
    r = _opt(lmps, mode="single", startup_cost=100.0)
    m = (60 - 30) * 7.5  # 225 per hour
    assert r.gross_profit == m * 3
    assert r.net_profit == m * 3 - 100.0
    assert r.fuel_used == 3 * 7.5
    assert r.fuel_used <= r.fuel_cap


# --- Task 4: multi-window selection -----------------------------------------
from core.optimizer import FUEL_EXHAUSTED, NO_CLEAR_STARTUP  # noqa: E402


def test_multi_takes_both_peaks_when_fuel_allows():
    # two runs: hours 1-2 and 5-7. Plenty of fuel, zero startup.
    lmps = [10, 50, 60, 10, 10, 55, 65, 62, 10]
    r = _opt(lmps, mode="multi", startup_cost=0.0)
    assert r.starts == 2
    assert r.dispatched_hours == 5
    assert sorted(r.runs, key=lambda x: x.start) == [Run(1, 2), Run(5, 7)]


def test_multi_drops_smaller_peak_when_fuel_limited():
    # BL = 7.5; fuel_cap 30 -> H_max = floor(30/7.5) = 4 hours total.
    # Runs len 2 (hours 1-2) and len 4 (hours 5-8). Best: take the 4-run (4h, 1 start).
    lmps = [10, 50, 60, 10, 10, 55, 65, 62, 58, 10]
    r = _opt(lmps, mode="multi", startup_cost=100.0, fuel_cap=30.0)
    assert r.dispatched_hours == 4
    assert r.starts == 1
    assert r.runs == [Run(5, 8)]
    assert (Run(1, 2), FUEL_EXHAUSTED) in r.skipped


def test_multi_excludes_run_that_cannot_clear_startup():
    # big run (len 4, hours 1-4) worth m*4, and a 1-hour spike (hour 6).
    lmps = [10, 55, 60, 62, 58, 10, 50, 10]
    r = _opt(lmps, mode="multi", startup_cost=500.0)
    # big run net = 225*4 - 500 = 400 (>0). Adding spike: +225 - 500 = -275 -> excluded.
    assert r.runs == [Run(1, 4)]
    assert r.starts == 1
    assert (Run(6, 6), NO_CLEAR_STARTUP) in r.skipped


def test_multi_net_equals_gross_minus_starts_times_startup():
    lmps = [10, 50, 60, 10, 55, 65, 10]
    r = _opt(lmps, mode="multi", startup_cost=50.0)
    assert r.net_profit == r.gross_profit - r.starts * 50.0


# --- Task 5: fuel-cap truncation within a run -------------------------------
def test_multi_truncates_a_single_run_to_the_fuel_budget():
    # one run len 5 (hours 1-5); BL 7.5; fuel_cap 30 -> H_max 4. Dispatch 4, leftover 1h fuel-exhausted.
    lmps = [10, 50, 55, 60, 65, 70, 10]
    r = _opt(lmps, mode="multi", fuel_cap=30.0, startup_cost=0.0)
    assert r.dispatched_hours == 4
    assert r.runs == [Run(1, 4)]
    assert (Run(5, 5), FUEL_EXHAUSTED) in r.skipped
    assert r.fuel_used == 4 * 7.5
