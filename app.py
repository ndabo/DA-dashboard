"""DA Dashboard — Streamlit entry point.

Phases 0-1: app shell plus the data layer wired in — a zone/date selects a
validated hourly DA LMP series (live Data Miner 2 feed or a CSV export), with
caching and clear "not published" messaging. Calculations (Phase 3) and the
polished step chart (Phase 4) come next; the chart here is interim. See plan.md.
"""
from __future__ import annotations

import io
from datetime import date

import pandas as pd
import streamlit as st

import config
from core.metrics import building_load
from data.loader import get_hourly_lmps, to_hourly_series
from data.pjm_client import PJMAPIError, load_from_csv

st.set_page_config(page_title="DA Dashboard", page_icon="⚡", layout="wide")


@st.cache_data(ttl=3600, show_spinner="Loading Day-Ahead LMPs…")
def load_series(zone: str, day: date, csv_bytes: bytes | None) -> pd.DataFrame:
    """Cached hourly series for (zone, day). Uses uploaded CSV when provided."""
    if csv_bytes is not None:
        raw = load_from_csv(io.BytesIO(csv_bytes))
        return to_hourly_series(raw, zone)
    return get_hourly_lmps(zone, day)


def sidebar_inputs() -> dict:
    """Render the parameter sidebar (plan.md §4) and return current values."""
    st.sidebar.header("Data")
    zone = st.sidebar.selectbox(
        "Transmission Zone",
        config.PJM_ZONES,
        index=config.PJM_ZONES.index(config.DEFAULT_ZONE),
    )
    day = st.sidebar.date_input("Delivery date", value=date(2026, 7, 23))
    source = st.sidebar.radio("Source", ["Live PJM API", "CSV export"], horizontal=True)
    csv_bytes = None
    if source == "CSV export":
        up = st.sidebar.file_uploader("Data Miner da_hrl_lmps CSV", type="csv")
        csv_bytes = up.getvalue() if up is not None else None

    st.sidebar.header("Inputs")
    lmp_strike = st.sidebar.number_input(
        "LMP Strike (L)  $/MWh", value=config.DEFAULTS["lmp_strike"], step=1
    )
    show_esa = st.sidebar.toggle("Show ESA Strike", value=True)
    esa_strike = st.sidebar.number_input(
        "ESA Strike (E)  $/MWh", value=config.DEFAULTS["esa_strike"], step=1
    )
    lcoe_strike = st.sidebar.number_input(
        "LCOE Strike  $/MWh", value=config.DEFAULTS["lcoe_strike"], step=1
    )
    prime_power = st.sidebar.number_input(
        "Engine Prime Power  MW", value=config.DEFAULTS["prime_power"], min_value=0, step=1
    )
    bl = building_load(prime_power)
    st.sidebar.metric("Building Load (75%)  MW", f"{bl:,.2f}")

    return {
        "zone": zone,
        "day": day,
        "source": source,
        "csv_bytes": csv_bytes,
        "lmp_strike": lmp_strike,
        "esa_strike": esa_strike,
        "show_esa": show_esa,
        "lcoe_strike": lcoe_strike,
        "prime_power": prime_power,
        "building_load": bl,
    }


def render_series(inp: dict) -> None:
    """Load and display the hourly series, handling empty/error states."""
    if inp["source"] == "CSV export" and inp["csv_bytes"] is None:
        st.info("Upload a Data Miner da_hrl_lmps CSV export to load prices.", icon="📄")
        return
    if inp["source"] == "Live PJM API" and not config.get_api_key():
        st.warning(
            "No PJM API key found. Set PJM_API_KEY in .env or "
            ".streamlit/secrets.toml, or switch Source to CSV export.",
            icon="⚠️",
        )
        return

    try:
        series = load_series(inp["zone"], inp["day"], inp["csv_bytes"])
    except PJMAPIError as e:
        st.error(str(e), icon="🛑")
        return

    if series.empty:
        st.info(
            f"No Day-Ahead prices for {inp['zone']} on {inp['day']:%Y-%m-%d}. "
            "DA prices publish ~13:30 ET the day before delivery.",
            icon="🕓",
        )
        return

    st.caption(f"{inp['zone']} · {inp['day']:%Y-%m-%d} · {len(series)} hourly intervals")
    st.line_chart(series, x="hour_ending", y="avg_da_lmp")  # interim; step chart in Phase 4
    with st.expander("Hourly series"):
        st.dataframe(series, hide_index=True, use_container_width=True)


def main() -> None:
    st.title("⚡ DA Dashboard")
    st.caption("PJM Day-Ahead LMP exposure, savings, and profit vs. ESA contract")

    inputs = sidebar_inputs()

    st.subheader("Day-Ahead LMP")
    render_series(inputs)

    cols = st.columns(3)
    cols[0].metric("Revenue", "—")
    cols[1].metric("Cost", "—")
    cols[2].metric("Profit", "—")
    st.caption("Metrics compute in Phase 3.")


if __name__ == "__main__":
    main()
