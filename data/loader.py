"""Zone filter + hourly averaging -> tidy hourly DA LMP series.

Phase 1 will implement the transform in plan.md §3: filter to the selected
zone, group by hour, average total_lmp_da across pricing nodes, and return a
tidy DataFrame [hour_ending, avg_da_lmp]. Handles partial days and DST
23-/25-hour days.
"""
from __future__ import annotations

import pandas as pd


def to_hourly_series(raw: pd.DataFrame, zone: str) -> pd.DataFrame:
    """Reduce raw feed rows to one average DA LMP per hour for ``zone``.

    Returns a tidy DataFrame ``[hour_ending, avg_da_lmp]`` (up to 24 rows;
    fewer for a partial/in-progress day).
    """
    raise NotImplementedError("Phase 1: implement zone filter + hourly average.")
