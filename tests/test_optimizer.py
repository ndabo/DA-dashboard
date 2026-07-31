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
