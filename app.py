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

import auth
import config
from chart import add_dispatch_strip, build_lmp_figure
from core.metrics import Results, building_load, compute
from core.optimizer import optimize
from data.loader import get_hourly_lmps, to_hourly_series
from data.pjm_client import PJMAPIError, load_from_csv


def _money(x: float) -> str:
    return f"${x:,.0f}"


def _rate(x: float | None) -> str:
    return "—" if x is None else f"${x:,.2f}/MWh"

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
    day = st.sidebar.date_input("Delivery date", value=date.today())
    source = st.sidebar.radio(
        "Source", ["Live PJM API", "CSV export"], horizontal=True, key="source"
    )
    csv_bytes = None
    if source == "CSV export":
        up = st.sidebar.file_uploader("Data Miner da_hrl_lmps CSV", type="csv")
        csv_bytes = up.getvalue() if up is not None else None

    st.sidebar.header("Inputs")
    lmp_strike = st.sidebar.number_input(
        "LMP Strike (L)  $/MWh",
        value=config.DEFAULTS["lmp_strike"],
        step=1,
        help="Dispatch threshold. DA LMPs can be negative, so this may be < 0.",
    )
    show_esa = st.sidebar.toggle("Show ESA Strike", value=True)
    esa_strike = st.sidebar.number_input(
        "ESA Strike (E)  $/MWh",
        value=config.DEFAULTS["esa_strike"],
        min_value=0,
        step=1,
        help="Contracted client billing rate. Non-negative.",
    )
    show_lcoe = st.sidebar.toggle("Show LCOE Strike", value=True)
    lcoe_strike = st.sidebar.number_input(
        "LCOE Strike  $/MWh",
        value=config.DEFAULTS["lcoe_strike"],
        min_value=0,
        step=1,
        help="Levelized cost of energy. Non-negative.",
    )
    prime_power = st.sidebar.number_input(
        "Engine Prime Power  MW",
        value=config.DEFAULTS["prime_power"],
        min_value=0,
        step=1,
        help="Nameplate capacity. Building Load = Prime Power × 75%.",
    )
    bl = building_load(prime_power)
    st.sidebar.metric("Building Load (75%)  MW", f"{bl:,.2f}")

    if esa_strike < lcoe_strike:
        st.sidebar.warning(
            f"ESA Strike (${esa_strike}) is below LCOE (${lcoe_strike}) — "
            f"negative spread of ${esa_strike - lcoe_strike}/MWh (a loss when "
            "dispatching).",
            icon="⚠️",
        )

    return {
        "zone": zone,
        "day": day,
        "source": source,
        "csv_bytes": csv_bytes,
        "lmp_strike": lmp_strike,
        "esa_strike": esa_strike,
        "show_esa": show_esa,
        "lcoe_strike": lcoe_strike,
        "show_lcoe": show_lcoe,
        "prime_power": prime_power,
        "building_load": bl,
    }


def load_series_or_message(inp: dict):
    """Load the hourly series for the shared inputs, or render a message and
    return None. Shared by both tabs so their empty/error handling is identical.
    """
    if inp["source"] == "CSV export" and inp["csv_bytes"] is None:
        st.info("Upload a Data Miner da_hrl_lmps CSV export to load prices.", icon="📄")
        return None
    if inp["source"] == "Live PJM API" and not config.get_api_key():
        st.warning(
            "No PJM API key found. Set PJM_API_KEY in .env or "
            ".streamlit/secrets.toml, or switch Source to CSV export.",
            icon="⚠️",
        )
        return None
    try:
        series = load_series(inp["zone"], inp["day"], inp["csv_bytes"])
    except PJMAPIError as e:
        st.error(str(e), icon="🛑")
        return None
    if series.empty:
        st.info(
            f"No Day-Ahead prices for {inp['zone']} on {inp['day']:%Y-%m-%d}. "
            "DA prices publish ~13:30 ET the day before delivery.",
            icon="🕓",
        )
        return None
    return series


def render_series(inp: dict) -> None:
    """Load and display the hourly series, handling empty/error states."""
    series = load_series_or_message(inp)
    if series is None:
        return

    r = compute(
        series["avg_da_lmp"].tolist(),
        inp["lmp_strike"],
        inp["esa_strike"],
        inp["lcoe_strike"],
        inp["prime_power"],
    )

    st.caption(f"{inp['zone']} · {inp['day']:%Y-%m-%d} · {len(series)} hourly intervals")
    fig = build_lmp_figure(
        series,
        inp["lmp_strike"],
        esa_strike=inp["esa_strike"],
        show_esa=inp["show_esa"],
        show_lcoe=inp["show_lcoe"],
        exposure=r.exposure,             # dashed line drawn only when Hours > 0
        lcoe_strike=inp["lcoe_strike"],  # drawn only when Show LCOE Strike is on
    )
    st.plotly_chart(fig, width="stretch")

    render_metrics(inp, r)

    with st.expander("Hourly series"):
        st.dataframe(series, hide_index=True, width="stretch")


def render_metrics(inp: dict, r: Results) -> None:
    """Display the Phase 3 figures (plan.md §5-6)."""
    if r.hours == 0:
        st.info(
            f"No hour clears the LMP Strike of ${inp['lmp_strike']}/MWh — "
            "zero dispatch hours, so all dollar figures are $0.",
            icon="ℹ️",
        )

    money_cols = st.columns(3)
    money_cols[0].metric("Revenue", _money(r.revenue), border=True)
    money_cols[1].metric("Cost", _money(r.cost), border=True)
    money_cols[2].metric("Profit", _money(r.profit), border=True)

    rate_cols = st.columns(4)
    rate_cols[0].metric("Hours dispatched", str(r.hours), border=True)
    rate_cols[1].metric("Exposure", _rate(r.exposure), border=True)
    rate_cols[2].metric("Customer Savings", _rate(r.savings), border=True)
    rate_cols[3].metric("GBD Power Spread", _rate(r.spread), border=True)


def main() -> None:
    auth.require_password()  # gate the whole app behind the shared password

    st.title("DA Dashboard")
    st.caption("PJM Day-Ahead LMP exposure, savings, and profit vs. ESA contract")

    inputs = sidebar_inputs()

    tab_dashboard, tab_optimizer = st.tabs(["Dashboard", "Dispatch optimizer"])
    with tab_dashboard:
        st.subheader("Day-Ahead LMP")
        render_series(inputs)
    with tab_optimizer:
        render_optimizer(inputs)


def render_optimizer(inp: dict) -> None:
    """Tab 2: apply operating limits and show the optimized dispatch schedule."""
    st.subheader("Dispatch optimizer")

    c1, c2, c3, c4, c5 = st.columns(5)
    mode_label = c1.segmented_control(
        "Dispatch mode", ["Single window", "Multi-window"], default="Multi-window"
    )
    min_run = c2.number_input("Min run (h)", min_value=1, value=1, step=1)
    max_run = c3.number_input("Max run (h)", min_value=1, value=24, step=1)
    startup_cost = c4.number_input("Startup cost ($/start)", min_value=0, value=0, step=50)
    fuel_cap = c5.number_input("Fuel cap (MWh/day)", min_value=0, value=1000, step=10)

    if max_run < min_run:
        st.warning("Max run must be ≥ Min run; clamping Max run up to Min run.", icon="⚠️")
        max_run = min_run

    # Only run the optimizer when the button is clicked; persist the last result
    # in session state so it survives unrelated reruns.
    if st.button("Run optimizer", type="primary"):
        series = load_series_or_message(inp)
        if series is None:
            st.session_state.pop("optimizer", None)
            return
        mode = "single" if mode_label == "Single window" else "multi"
        r = optimize(
            series["avg_da_lmp"].tolist(),
            lmp_strike=inp["lmp_strike"],
            esa=inp["esa_strike"],
            lcoe=inp["lcoe_strike"],
            prime_power=inp["prime_power"],
            mode=mode,
            min_run=int(min_run),
            max_run=int(max_run),
            startup_cost=float(startup_cost),
            fuel_cap=float(fuel_cap),
        )
        st.session_state["optimizer"] = {
            "r": r,
            "series": series,
            "lmp_strike": inp["lmp_strike"],
            "esa_strike": inp["esa_strike"],
            "lcoe_strike": inp["lcoe_strike"],
            "show_esa": inp["show_esa"],
            "show_lcoe": inp["show_lcoe"],
        }

    state = st.session_state.get("optimizer")
    if state is None:
        st.info("Set your operating limits above and click **Run optimizer**.", icon="▶️")
        return

    r = state["r"]
    fig = build_lmp_figure(
        state["series"],
        state["lmp_strike"],
        esa_strike=state["esa_strike"],
        show_esa=state["show_esa"],
        show_lcoe=state["show_lcoe"],
        lcoe_strike=state["lcoe_strike"],
    )
    add_dispatch_strip(fig, r.dispatched_mask)
    st.plotly_chart(fig, width="stretch")

    cards = st.columns(5)
    cards[0].metric("Net Profit", _money(r.net_profit), border=True)
    cards[1].metric("Gross Profit", _money(r.gross_profit), border=True)
    cards[2].metric("Dispatched Hours", str(r.dispatched_hours), border=True)
    cards[3].metric("Starts", str(r.starts), border=True)
    cards[4].metric("Fuel Used vs Cap", f"{r.fuel_used:g} / {r.fuel_cap:g} MWh", border=True)

    if r.dispatched_hours == 0:
        st.info(
            "Nothing dispatched — check that ESA > LCOE, there are hours above "
            "the LMP strike, and the fuel cap covers at least one run.",
            icon="ℹ️",
        )

    if r.skipped:
        with st.expander(f"Skipped hours ({len(r.skipped)})"):
            for run, reason in r.skipped:
                st.write(f"HE {run.start + 1}–{run.end + 1}: {reason}")


if __name__ == "__main__":
    main()
