# DA Dashboard

A Streamlit dashboard that pulls PJM Day-Ahead hourly LMPs for a selected
transmission zone, overlays contract/operational reference prices as a step
plot, and calculates exposure, savings, revenue, cost, and profit against an
ESA contract.

## Branching model

- **`main`** — production. Protected baseline; releases only.
- **`development`** — active development. All feature work happens here and is
  merged into `main` via pull request when ready to ship.

## Getting started

```bash
git checkout development
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # added in Phase 0
streamlit run app.py
```

## Configuration

The PJM Data Miner 2 subscription key is loaded from a local `.env`
(`PJM_API_KEY=...`) or `.streamlit/secrets.toml`. **Neither is committed** —
both are gitignored. See `plan.md` (on the `development` branch) for the full
architecture and phased build order.
