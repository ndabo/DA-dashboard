"""PJM Data Miner 2 API client for the da_hrl_lmps feed.

Phase 1 will implement auth (Ocp-Apim-Subscription-Key), paging
(rowCount/startRow), and retry-with-backoff on 429/5xx. This module is a
stub scaffold; see plan.md §3.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

import config


def fetch_da_hrl_lmps(zone: str, day: date, api_key: str | None = None) -> pd.DataFrame:
    """Fetch raw hourly DA LMP rows for one zone and one day.

    Returns a DataFrame with the columns in ``config.DA_LMP_FIELDS``. Paging
    and retries are added in Phase 1.
    """
    raise NotImplementedError("Phase 1: implement Data Miner 2 fetch + paging.")


def load_from_csv(path: str) -> pd.DataFrame:
    """Offline fallback: load a Data Miner CSV export as the same schema.

    Used for deterministic tests and building without an API dependency
    (plan.md §3 build-time safety net).
    """
    raise NotImplementedError("Phase 1: implement CSV fallback loader.")
