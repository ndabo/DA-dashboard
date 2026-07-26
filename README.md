# DA Dashboard

A Streamlit dashboard that pulls **PJM Day-Ahead hourly LMPs** for a selected
transmission zone, renders them as a step chart, and calculates exposure,
savings, revenue, cost, and profit against an ESA contract.

- **Dispatch model:** every hour where `DA LMP > LMP Strike` (dispatch hours
  are highlighted in red on the chart).
- **Data:** live PJM Data Miner 2 `da_hrl_lmps` feed, or a CSV export for
  offline use.

The full spec, architecture, and phased build order live in `plan.md` on the
`development` branch.

## Features

- Live PJM Data Miner 2 fetch (paging + retry/backoff) **or** CSV upload.
- Zonal price = simple average of `total_lmp_da` across all pricing nodes in
  the zone, per hour (validated against a real Data Miner pivot).
- Plotly `vh` step chart with dashed reference lines: **LMP Strike** (always),
  **ESA Strike** (toggle), **Exposure** (only when Hours > 0). LCOE is never
  plotted. Dispatch hours (above the strike) are drawn in red.
- Live metric cards: Revenue, Cost, Profit; plus Hours, Exposure, Savings,
  Spread.
- Handles empty/not-yet-published days, API outages, and DST 23-/25-hour days.

## Branching model

- **`main`** — production. Protected baseline; releases only.
- **`development`** — active development. All feature work happens here and is
  merged into `main` via pull request when ready to ship.

## Getting started

```bash
git checkout development
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py           # opens http://localhost:8501
```

### Configuration

Two settings, both resolved from Streamlit secrets first, then env / `.env`:

- `PJM_API_KEY` — Data Miner 2 subscription key.
- `APP_PASSWORD` — shared access password. The whole app is gated behind it;
  anyone without it can't use the tool. If it's unset the app **fails closed**
  (nobody gets in) rather than deploying world-open.

**Neither `.env` nor `.streamlit/secrets.toml` is committed** — both are
gitignored. Copy the template to get started:

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # then edit
# or, for local dev, a .env with:
#   PJM_API_KEY  = "your-key"
#   APP_PASSWORD = "your-shared-password"
```

## Usage

1. Pick a **Transmission Zone** and **Delivery date** in the sidebar.
2. Choose a **Source**: *Live PJM API* (needs a key) or *CSV export* (upload a
   Data Miner `da_hrl_lmps` CSV).
3. Set **LMP Strike**, **ESA Strike** (+ toggle), **LCOE Strike**, and
   **Engine Prime Power**. Building Load is computed as `Prime Power × 75%`.
4. Read the step chart (red = dispatch hours) and the metric cards.

DA prices publish ~13:30 ET the day before delivery; requesting an
unpublished day shows a clear message rather than an error.

## Calculations

Let `Pᵢ` = DA LMP for hour *i*, `L` = LMP Strike, `E` = ESA Strike,
`BL` = Building Load. Dispatch set `D = { i : Pᵢ > L }`, `Hours = |D|`.

| Figure | Formula | Unit |
|---|---|---|
| Exposure | `mean(Pᵢ for i in D)` | $/MWh |
| Savings | `Exposure − L` | $/MWh |
| Revenue | `E × Hours × BL` | $ |
| Cost | `LCOE × Hours × BL` | $ |
| Spread | `E − LCOE` | $/MWh |
| Profit | `Spread × Hours × BL` | $ |

When `Hours = 0`, Exposure/Savings are undefined and all dollar figures are $0.

## Testing

```bash
pytest -q
```

Includes a validation test that reproduces a real PSEG 2026-07-23 Data Miner
pivot exactly, plus DST and edge-case coverage.

## Deploy (Streamlit Community Cloud)

1. Push `main` (or a release branch) to GitHub.
2. On [share.streamlit.io](https://share.streamlit.io), create an app pointing
   at `app.py`.
3. In **App settings → Secrets**, add:
   ```toml
   PJM_API_KEY  = "your-data-miner-2-subscription-key"
   APP_PASSWORD = "your-shared-password"
   ```
4. Deploy. Secrets are read via `config.get_api_key()` /
   `config.get_app_password()`; nothing sensitive is in the repo. Share the
   URL and the password with your partner — the password gate blocks anyone
   else, even though the app is publicly reachable.

## Project structure

```
app.py                    # Streamlit UI
chart.py                  # Plotly step chart
config.py                 # zones, defaults, load factor, API key resolver
core/metrics.py           # dispatch set, exposure, savings, dollars
data/pjm_client.py        # Data Miner 2 client (paging, retry) + CSV loader
data/loader.py            # zone filter + hourly averaging
tests/                    # unit tests + fixtures
.streamlit/               # theme (config.toml); secrets.toml is gitignored
```
