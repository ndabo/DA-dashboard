"""Tests for data.loader.to_hourly_series (plan.md §3 transform)."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from data.loader import get_hourly_lmps, to_hourly_series

FIXTURES = Path(__file__).parent / "fixtures"


def _raw(rows: list[dict]) -> pd.DataFrame:
    """Build a raw feed-shaped DataFrame from concise row dicts."""
    return pd.DataFrame(rows)


def test_averages_total_lmp_across_all_node_types_per_hour():
    # Per the real feed, the zonal price is the simple average of total_lmp_da
    # across ALL pnodes regardless of type (LOAD/GEN/EHV).
    raw = _raw(
        [
            {"datetime_beginning_ept": "2026-01-15 00:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 10.0},
            {"datetime_beginning_ept": "2026-01-15 00:00", "zone": "AAA", "type": "GEN", "total_lmp_da": 20.0},
            {"datetime_beginning_ept": "2026-01-15 00:00", "zone": "AAA", "type": "EHV", "total_lmp_da": 30.0},
            {"datetime_beginning_ept": "2026-01-15 01:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 40.0},
            {"datetime_beginning_ept": "2026-01-15 01:00", "zone": "AAA", "type": "GEN", "total_lmp_da": 60.0},
        ]
    )
    out = to_hourly_series(raw, "AAA")
    assert list(out.columns) == ["hour_ending", "avg_da_lmp"]
    assert out["avg_da_lmp"].tolist() == [20.0, 50.0]


def test_excludes_other_zones():
    raw = _raw(
        [
            {"datetime_beginning_ept": "2026-01-15 00:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 10.0},
            {"datetime_beginning_ept": "2026-01-15 00:00", "zone": "BBB", "type": "LOAD", "total_lmp_da": 999.0},
        ]
    )
    out = to_hourly_series(raw, "AAA")
    assert out["avg_da_lmp"].tolist() == [10.0]


def test_hour_ending_is_sequential_from_one_in_chronological_order():
    raw = _raw(
        [
            {"datetime_beginning_ept": "2026-01-15 02:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 3.0},
            {"datetime_beginning_ept": "2026-01-15 00:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 1.0},
            {"datetime_beginning_ept": "2026-01-15 01:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 2.0},
        ]
    )
    out = to_hourly_series(raw, "AAA")
    assert out["hour_ending"].tolist() == [1, 2, 3]
    assert out["avg_da_lmp"].tolist() == [1.0, 2.0, 3.0]  # sorted by time, not input order


def test_partial_day_returns_only_available_hours():
    raw = _raw(
        [
            {"datetime_beginning_ept": "2026-01-15 00:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 5.0},
            {"datetime_beginning_ept": "2026-01-15 01:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 6.0},
        ]
    )
    out = to_hourly_series(raw, "AAA")
    assert len(out) == 2  # no fabricated 24 hours


def test_missing_zone_returns_empty_frame_with_columns():
    raw = _raw(
        [
            {"datetime_beginning_ept": "2026-01-15 00:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 5.0},
        ]
    )
    out = to_hourly_series(raw, "ZZZ")
    assert list(out.columns) == ["hour_ending", "avg_da_lmp"]
    assert len(out) == 0


def test_dst_fall_back_keeps_repeated_hour_distinct_by_utc():
    # Nov fall-back: 01:00 EPT occurs twice (25-hour day), distinguishable only
    # by the UTC instant. Grouping by EPT alone would wrongly merge them.
    raw = _raw(
        [
            {"datetime_beginning_utc": "2026-11-01 04:00", "datetime_beginning_ept": "2026-11-01 00:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 10.0},
            {"datetime_beginning_utc": "2026-11-01 05:00", "datetime_beginning_ept": "2026-11-01 01:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 20.0},
            {"datetime_beginning_utc": "2026-11-01 06:00", "datetime_beginning_ept": "2026-11-01 01:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 30.0},
        ]
    )
    out = to_hourly_series(raw, "AAA")
    assert out["hour_ending"].tolist() == [1, 2, 3]           # 3 distinct hours
    assert out["avg_da_lmp"].tolist() == [10.0, 20.0, 30.0]   # NOT merged to [10, 25]


def test_dst_spring_forward_counts_only_real_hours():
    # Mar spring-forward: 02:00 EPT does not exist (23-hour day).
    raw = _raw(
        [
            {"datetime_beginning_utc": "2026-03-08 06:00", "datetime_beginning_ept": "2026-03-08 01:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 5.0},
            {"datetime_beginning_utc": "2026-03-08 07:00", "datetime_beginning_ept": "2026-03-08 03:00", "zone": "AAA", "type": "LOAD", "total_lmp_da": 6.0},
        ]
    )
    out = to_hourly_series(raw, "AAA")
    assert out["hour_ending"].tolist() == [1, 2]  # only the two real hours


def test_get_hourly_lmps_from_csv_path():
    out = get_hourly_lmps(
        "PSEG", date(2026, 7, 23), csv_path=FIXTURES / "pseg_20260723_raw.csv"
    )
    assert len(out) == 24


def test_get_hourly_lmps_uses_injected_fetch():
    raw = pd.read_csv(FIXTURES / "pseg_20260723_raw.csv")

    def fake_fetch(zone, day, api_key=None):
        return raw

    out = get_hourly_lmps("PSEG", date(2026, 7, 23), fetch=fake_fetch)
    assert len(out) == 24


def test_matches_real_pseg_pivot():
    # Exit criterion (plan.md §3): transform reproduces a manual Data Miner
    # pivot for one real day (PSEG, 2026-07-23).
    raw = pd.read_csv(FIXTURES / "pseg_20260723_raw.csv")
    expected = pd.read_csv(FIXTURES / "pseg_20260723_hourly_expected.csv")
    out = to_hourly_series(raw, "PSEG")
    assert out["hour_ending"].tolist() == expected["hour_ending"].tolist()
    pd.testing.assert_series_equal(
        out["avg_da_lmp"].round(6),
        expected["avg_da_lmp"].round(6),
        check_names=False,
    )
