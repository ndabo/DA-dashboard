"""Tests for data.pjm_client: CSV fallback + Data Miner 2 fetch (paging/retry)."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import requests

import config
from data.pjm_client import PJMAPIError, fetch_da_hrl_lmps, load_from_csv

FIXTURES = Path(__file__).parent / "fixtures"


# --- load_from_csv ----------------------------------------------------------
def test_load_from_csv_returns_kept_fields():
    df = load_from_csv(FIXTURES / "pseg_20260723_raw.csv")
    for col in config.DA_LMP_FIELDS:
        assert col in df.columns
    assert len(df) == 18792


def test_load_from_csv_feeds_the_transform():
    # CSV path must be a drop-in for the API path into to_hourly_series.
    from data.loader import to_hourly_series

    df = load_from_csv(FIXTURES / "pseg_20260723_raw.csv")
    assert len(to_hourly_series(df, "PSEG")) == 24


# --- fetch_da_hrl_lmps: fake HTTP session ----------------------------------
class _Resp:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = "error"

    def json(self):
        return self._payload


class _FakeSession:
    """Records requests and returns a scripted queue of responses."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "params": params})
        item = self._responses.pop(0)
        if isinstance(item, Exception):  # simulate a network failure
            raise item
        return item


def _rows(n, start_id=0):
    return [
        {"zone": "PSEG", "type": "LOAD", "total_lmp_da": 10.0, "pnode_id": start_id + i}
        for i in range(n)
    ]


def test_fetch_sends_subscription_key_header():
    sess = _FakeSession([_Resp(200, {"items": _rows(2), "totalRows": 2})])
    fetch_da_hrl_lmps("PSEG", date(2026, 7, 23), api_key="secret-key", session=sess)
    assert sess.calls[0]["headers"]["Ocp-Apim-Subscription-Key"] == "secret-key"


def test_fetch_pages_until_all_rows_retrieved():
    sess = _FakeSession(
        [
            _Resp(200, {"items": _rows(2, 0), "totalRows": 5}),
            _Resp(200, {"items": _rows(2, 2), "totalRows": 5}),
            _Resp(200, {"items": _rows(1, 4), "totalRows": 5}),
        ]
    )
    df = fetch_da_hrl_lmps(
        "PSEG", date(2026, 7, 23), api_key="k", session=sess, page_size=2
    )
    assert len(df) == 5
    assert [c["params"]["startRow"] for c in sess.calls] == [1, 3, 5]


def test_fetch_requests_a_full_day_ept_range():
    # Data Miner 2 needs a datetime range, inclusive of both endpoints; the
    # 00:00-to-23:59 window yields exactly the 24 hourly marks (verified live).
    sess = _FakeSession([_Resp(200, {"items": _rows(1), "totalRows": 1})])
    fetch_da_hrl_lmps("PSEG", date(2026, 7, 23), api_key="k", session=sess)
    assert (
        sess.calls[0]["params"]["datetime_beginning_ept"]
        == "2026-07-23 00:00 to 2026-07-23 23:59"
    )


def test_fetch_retries_on_5xx_then_succeeds():
    slept = []
    sess = _FakeSession(
        [
            _Resp(503),
            _Resp(500),
            _Resp(200, {"items": _rows(1), "totalRows": 1}),
        ]
    )
    df = fetch_da_hrl_lmps(
        "PSEG", date(2026, 7, 23), api_key="k", session=sess,
        sleep=lambda s: slept.append(s), max_retries=3,
    )
    assert len(df) == 1
    assert len(slept) == 2  # two retries before success


def test_fetch_retries_on_network_error_then_succeeds():
    slept = []
    sess = _FakeSession(
        [
            requests.ConnectionError("connection reset"),
            _Resp(200, {"items": _rows(1), "totalRows": 1}),
        ]
    )
    df = fetch_da_hrl_lmps(
        "PSEG", date(2026, 7, 23), api_key="k", session=sess,
        sleep=lambda s: slept.append(s), max_retries=3,
    )
    assert len(df) == 1
    assert len(slept) == 1  # one backoff before success


def test_fetch_raises_pjmapierror_after_network_errors_exhaust_retries():
    sess = _FakeSession([requests.Timeout("timed out") for _ in range(5)])
    with pytest.raises(PJMAPIError):
        fetch_da_hrl_lmps(
            "PSEG", date(2026, 7, 23), api_key="k", session=sess,
            sleep=lambda s: None, max_retries=3,
        )


def test_fetch_raises_after_exhausting_retries():
    sess = _FakeSession([_Resp(500) for _ in range(5)])
    with pytest.raises(PJMAPIError):
        fetch_da_hrl_lmps(
            "PSEG", date(2026, 7, 23), api_key="k", session=sess,
            sleep=lambda s: None, max_retries=3,
        )


def test_fetch_returns_empty_frame_when_no_rows_published():
    sess = _FakeSession([_Resp(200, {"items": [], "totalRows": 0})])
    df = fetch_da_hrl_lmps("PSEG", date(2026, 7, 23), api_key="k", session=sess)
    assert df.empty
    assert list(df.columns) == config.DA_LMP_FIELDS


def test_fetch_requires_api_key(monkeypatch):
    # With no key passed and none resolvable from env/secrets, fail fast.
    monkeypatch.setattr(config, "get_api_key", lambda: None)
    with pytest.raises(PJMAPIError):
        fetch_da_hrl_lmps("PSEG", date(2026, 7, 23), api_key=None, session=_FakeSession([]))
