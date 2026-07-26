"""Zone filter + hourly averaging -> tidy hourly DA LMP series.

Phase 1 will implement the transform in plan.md §3: filter to the selected
zone, group by hour, average total_lmp_da across pricing nodes, and return a
tidy DataFrame [hour_ending, avg_da_lmp]. Handles partial days and DST
23-/25-hour days.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from data.pjm_client import fetch_da_hrl_lmps, load_from_csv


HOURLY_COLUMNS = ["hour_ending", "avg_da_lmp"]


def to_hourly_series(raw: pd.DataFrame, zone: str) -> pd.DataFrame:
    """Reduce raw feed rows to one average DA LMP per hour for ``zone``.

    Filters to ``zone``, then averages ``total_lmp_da`` across all pricing
    nodes (every node type) for each hour. Returns a tidy DataFrame
    ``[hour_ending, avg_da_lmp]`` sorted chronologically, with ``hour_ending``
    numbered 1..N over the hours actually present.

    Hours are keyed on ``datetime_beginning_utc`` when available so the
    November fall-back day keeps its repeated 01:00 EPT as two distinct hours
    (25-hour day); spring-forward (23-hour) and partial days carry only their
    real hours. Falls back to ``datetime_beginning_ept`` if UTC is absent.
    """
    subset = raw[raw["zone"] == zone]
    if subset.empty:
        return pd.DataFrame(columns=HOURLY_COLUMNS)

    hour_key = (
        "datetime_beginning_utc"
        if "datetime_beginning_utc" in subset.columns
        else "datetime_beginning_ept"
    )
    hours = pd.to_datetime(subset[hour_key])
    hourly = (
        subset.assign(_hour=hours)
        .groupby("_hour", as_index=False)["total_lmp_da"]
        .mean()
        .sort_values("_hour")
        .reset_index(drop=True)
    )
    return pd.DataFrame(
        {
            "hour_ending": range(1, len(hourly) + 1),
            "avg_da_lmp": hourly["total_lmp_da"].to_numpy(),
        }
    )


def get_hourly_lmps(
    zone: str,
    day: date,
    *,
    api_key: str | None = None,
    csv_path: str | Path | None = None,
    fetch=fetch_da_hrl_lmps,
) -> pd.DataFrame:
    """Load the tidy hourly DA LMP series for ``zone`` on ``day``.

    Pulls from a local Data Miner CSV export when ``csv_path`` is given
    (offline dev), otherwise from the live feed via ``fetch``. Returns the
    same ``[hour_ending, avg_da_lmp]`` frame in both cases; empty when the
    day's prices aren't published yet.
    """
    if csv_path is not None:
        raw = load_from_csv(csv_path)
    else:
        raw = fetch(zone, day, api_key=api_key)
    return to_hourly_series(raw, zone)
