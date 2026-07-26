"""DA Dashboard — Streamlit entry point.

Phase 0 scaffold: renders the shell (title, sidebar inputs, API-key status,
placeholders for the chart and metric cards). Data, calculations, and
visualization are wired up in Phases 1-4. See plan.md.
"""
from __future__ import annotations

from datetime import date

import streamlit as st

import config
from core.metrics import building_load

st.set_page_config(page_title="DA Dashboard", page_icon="⚡", layout="wide")


def sidebar_inputs() -> dict:
    """Render the parameter sidebar (plan.md §4) and return current values."""
    st.sidebar.header("Inputs")
    zone = st.sidebar.selectbox(
        "Transmission Zone",
        config.PJM_ZONES,
        index=config.PJM_ZONES.index(config.DEFAULT_ZONE),
    )
    day = st.sidebar.date_input("Delivery date", value=date.today())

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
        "lmp_strike": lmp_strike,
        "esa_strike": esa_strike,
        "show_esa": show_esa,
        "lcoe_strike": lcoe_strike,
        "prime_power": prime_power,
        "building_load": bl,
    }


def main() -> None:
    st.title("⚡ DA Dashboard")
    st.caption("PJM Day-Ahead LMP exposure, savings, and profit vs. ESA contract")

    inputs = sidebar_inputs()

    if config.get_api_key():
        st.success("PJM API key detected.", icon="✅")
    else:
        st.warning(
            "No PJM API key found. Set PJM_API_KEY in .env or "
            ".streamlit/secrets.toml.",
            icon="⚠️",
        )

    st.info(
        "Phase 0 scaffold. Data layer, calculations, and the step chart are "
        "wired up in Phases 1-4 (see plan.md).",
        icon="🚧",
    )

    st.subheader("Day-Ahead LMP")
    st.empty()  # step chart mounts here (Phase 4)

    cols = st.columns(3)
    cols[0].metric("Revenue", "—")
    cols[1].metric("Cost", "—")
    cols[2].metric("Profit", "—")

    with st.expander("Current inputs"):
        st.json(inputs)


if __name__ == "__main__":
    main()
