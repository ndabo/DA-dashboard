"""Static configuration and settings for the DA Dashboard.

Single source of truth for zones, defaults, the hardcoded load factor, the
zone-aggregation toggle, and PJM Data Miner 2 endpoint constants. See plan.md.
"""
from __future__ import annotations

import os
from pathlib import Path

# Load a local .env for development (no-op if python-dotenv or .env is absent).
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent / ".env")
except Exception:  # pragma: no cover - optional dependency at import time
    pass


# --- PJM transmission zones -------------------------------------------------
# `zone` values as published on Data Miner 2's da_hrl_lmps feed.
PJM_ZONES: list[str] = [
    "AECO", "AEP", "APS", "ATSI", "BGE", "COMED", "DAY", "DEOK", "DOM", "DPL",
    "DUQ", "EKPC", "JCPL", "METED", "PECO", "PENELEC", "PEPCO", "PPL", "PSEG",
    "RECO",
]
DEFAULT_ZONE = "COMED"


# --- Model constants (spec v1) ---------------------------------------------
# Building Load = Prime Power * BUILDING_LOAD_FACTOR. Hardcoded, non-editable
# per spec. Promote to an input only if it ever varies by site (plan.md §1).
BUILDING_LOAD_FACTOR = 0.75

# Zone price series: simple average across the zone's pricing nodes, or PJM's
# single zonal aggregate node. Validated in Phase 1 (plan.md §1 open item).
USE_ZONAL_AGGREGATE_NODE = False  # False = simple average across pnodes


# --- Data Miner 2 -----------------------------------------------------------
PJM_API_BASE = "https://api.pjm.com/api/v1"
DA_HRL_LMPS_FEED = "da_hrl_lmps"
API_ROW_LIMIT = 50000  # per-call row cap; page beyond this with startRow

# Fields kept from the feed (plan.md §3). datetime_beginning_utc is the
# unambiguous hour key for DST 25-hour (fall-back) days.
DA_LMP_FIELDS = [
    "datetime_beginning_utc",
    "datetime_beginning_ept",
    "pnode_id",
    "pnode_name",
    "zone",
    "type",
    "total_lmp_da",
]


# --- Default input values (plan.md §4) -------------------------------------
DEFAULTS = {
    "lmp_strike": 40,   # $/MWh dispatch threshold (L)
    "esa_strike": 60,   # $/MWh contracted client billing rate (E)
    "lcoe_strike": 30,  # $/MWh levelized cost
    "prime_power": 10,  # MW nameplate
}


def get_api_key() -> str | None:
    """Resolve the PJM subscription key.

    Order: Streamlit secrets (deployment) -> environment / .env (local dev).
    Returns None if unset so the UI can message clearly instead of crashing.
    """
    try:  # Streamlit secrets are preferred when deployed.
        import streamlit as st

        if "PJM_API_KEY" in st.secrets:
            return str(st.secrets["PJM_API_KEY"]).strip()
    except Exception:
        pass

    key = os.getenv("PJM_API_KEY")
    if key:
        return key.strip().strip('"').strip("'")
    return None


def get_app_password() -> str | None:
    """Resolve the shared access password (Streamlit secrets or env/.env).

    Returns None when unset so the gate can fail closed instead of allowing
    open access.
    """
    try:
        import streamlit as st

        if "APP_PASSWORD" in st.secrets:
            return str(st.secrets["APP_PASSWORD"])
    except Exception:
        pass

    pw = os.getenv("APP_PASSWORD")
    if pw:
        return pw.strip().strip('"').strip("'")
    return None
