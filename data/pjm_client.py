"""PJM Data Miner 2 API client for the da_hrl_lmps feed.

Handles auth (Ocp-Apim-Subscription-Key), paging (startRow/rowCount), and
retry-with-backoff on 429/5xx. A CSV fallback mirrors the same schema for
offline development and deterministic tests. See plan.md §3.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pandas as pd
import requests

import config

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class PJMAPIError(RuntimeError):
    """Raised when the Data Miner 2 request cannot be completed."""


def load_from_csv(path: str | Path) -> pd.DataFrame:
    """Load a Data Miner CSV export as the raw feed schema.

    Offline fallback and deterministic test fixture (plan.md §3). Parses
    ``datetime_beginning_ept`` to datetime so it drops straight into
    ``loader.to_hourly_series``.
    """
    return pd.read_csv(path, parse_dates=["datetime_beginning_ept"])


def _get_with_retry(
    session,
    url: str,
    headers: dict,
    params: dict,
    max_retries: int,
    backoff: float,
    sleep: Callable[[float], None],
) -> dict:
    """GET with exponential backoff on network errors, rate limits, and 5xx."""
    last_error = None
    for attempt in range(max_retries + 1):
        try:
            resp = session.get(url, headers=headers, params=params, timeout=30)
        except requests.RequestException as exc:  # connection reset, timeout, DNS
            last_error = f"network error: {exc}"
            if attempt == max_retries:
                break
            sleep(backoff * (2 ** attempt))
            continue

        if resp.status_code == 200:
            return resp.json()
        last_error = f"HTTP {resp.status_code}"
        if resp.status_code not in RETRYABLE_STATUS or attempt == max_retries:
            break
        sleep(backoff * (2 ** attempt))

    raise PJMAPIError(
        f"Data Miner 2 request failed ({last_error}) after "
        f"{max_retries + 1} attempt(s)."
    )


def fetch_da_hrl_lmps(
    zone: str,
    day: date,
    api_key: str | None = None,
    *,
    session=None,
    page_size: int = config.API_ROW_LIMIT,
    max_retries: int = 3,
    backoff: float = 0.5,
    sleep: Callable[[float], None] = time.sleep,
) -> pd.DataFrame:
    """Fetch all hourly DA LMP rows for one zone and one day.

    Pages through the feed until every row is retrieved. Returns a DataFrame
    with ``config.DA_LMP_FIELDS``; empty (with those columns) when the day's
    prices are not yet published, so the UI can message clearly.
    """
    api_key = api_key or config.get_api_key()
    if not api_key:
        raise PJMAPIError(
            "No PJM API key. Set PJM_API_KEY in .env or .streamlit/secrets.toml."
        )

    if session is None:  # pragma: no cover - real transport, exercised live
        session = requests.Session()

    url = f"{config.PJM_API_BASE}/{config.DA_HRL_LMPS_FEED}"
    headers = {"Ocp-Apim-Subscription-Key": api_key}
    # Data Miner 2 filters on a range, inclusive of both ends; 00:00-to-23:59
    # captures exactly the 24 hourly marks for the day (verified live).
    d = day.isoformat()
    ept_range = f"{d} 00:00 to {d} 23:59"

    rows: list[dict] = []
    start_row = 1
    while True:
        params = {
            "startRow": start_row,
            "rowCount": page_size,
            "zone": zone,
            "datetime_beginning_ept": ept_range,
            "fields": ",".join(config.DA_LMP_FIELDS),
        }
        data = _get_with_retry(
            session, url, headers, params, max_retries, backoff, sleep
        )
        items = data.get("items", [])
        rows.extend(items)
        total = data.get("totalRows", len(rows))
        start_row += len(items)
        if not items or len(rows) >= total:
            break

    if not rows:
        return pd.DataFrame(columns=config.DA_LMP_FIELDS)
    return pd.DataFrame(rows)
