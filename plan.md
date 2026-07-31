# DA Dashboard — Project Plan

**Goal:** A Streamlit dashboard that pulls PJM Day-Ahead hourly LMPs for a selected transmission zone, overlays contract/operational reference prices as a step plot, and calculates exposure, savings, revenue, cost, and profit against an ESA contract.

**Aligned to:** *DA Specs and Requirements* (rev. 7/24/26).

**Decisions locked in:**
- Data source: live PJM Data Miner 2 API, `da_hrl_lmps` feed (subscription key available).
- Dispatch model: **all hours where DA LMP > LMP Strike** (per revised spec — no window optimization in v1).
- Constraints (min run, fuel, startup): **deferred to v2.** v1 ships the spec exactly.
- This document is planning only; no code is being shipped yet.

---

## 1. Spec review status

The 7/24/26 revision resolved most of the earlier concerns. Current status:

- **Revenue naming — RESOLVED.** "OPEX Strike" is now "ESA Strike," an explicit contracted client billing rate. Revenue driven by a contract price is intentional.
- **"Hours" ambiguity — RESOLVED.** Now an explicit set: `D = { i : P_i > L }`.
- **Blank Inputs/Output — RESOLVED.** Parameter table and Display section are now complete.
- **Wholesale vs. retail — HANDLED WELL.** Savings is defined as a wholesale-to-wholesale spread (Exposure − LMP Strike), avoiding an invalid retail-vs-wholesale subtraction.

**Still open (carried forward):**
- **Zone aggregation method (was 1.4).** Spec uses a simple average of Total LMP DA across all pricing nodes in the zone. PJM also publishes a single zonal aggregate node; the two can differ. Recommend a config toggle to validate the simple average against PJM's zonal figure.
- **DA data timing (was 1.5).** DA LMPs publish ~13:30 ET the day before delivery. "Current day" data exists, but the app must message clearly when a requested day isn't published yet.
- **Building Load 75% factor (new).** `Building Load = Prime Power × 75%` is hardcoded and non-editable per spec. Flagging only: if that 75% ever varies by site, it should become an input. For v1 it stays a constant.

---

## 2. Architecture

Single-page Streamlit app, layered so data and calculation logic are testable independently of the UI.

```
app.py                    # Streamlit UI: sidebar inputs, step chart, metric cards
data/pjm_client.py        # Data Miner 2 API client (auth, paging, retries)
data/loader.py            # zone filter + hourly averaging -> tidy DataFrame
core/metrics.py           # dispatch set, exposure, savings, revenue, cost, profit
config.py                 # zones list, defaults, aggregation toggle, load factor (0.75)
.streamlit/secrets.toml   # PJM subscription key (never committed)
tests/                    # unit tests for loader + metrics
```

**Data flow:** sidebar inputs → `pjm_client` fetches raw hourly LMPs → `loader` filters zone + averages to one value per hour → `metrics` computes dispatch set and all figures → UI renders step chart + metric cards.

**Key libraries:** `streamlit`, `pandas`, `plotly`, `requests`, `pytest`. No database — DA data cached in-session with `st.cache_data`.

---

## 3. Data layer (Objective 1)

**Endpoint:** `da_hrl_lmps` feed on Data Miner 2 (REST, `Ocp-Apim-Subscription-Key` header).

**Request parameters:**
- `datetime_beginning_ept`: start = earliest hour of the current day; end = blank (bounded to one day in practice to control payload).
- Row filter on the selected transmission zone.
- Paging: the feed caps rows per call (`rowCount`/`startRow`); page until exhausted.

**Fields to keep:** `datetime_beginning_ept`, `pnode_id`, `pnode_name`, `zone`, `type`, `total_lmp_da`.

**Transform (`loader.py`):**
1. Filter to the selected transmission zone.
2. Group by hour, average `total_lmp_da` across pricing nodes → up to 24 hourly values ($/MWh); fewer for a partial/in-progress day.
3. Return tidy DataFrame `[hour_ending, avg_da_lmp]`.

**Build-time safety net:** add a "load from CSV" path (Data Miner exports the same feed as CSV) for offline development and as the deterministic test fixture — no API dependency while building the metrics/UI.

**Caching & resilience:** `st.cache_data(ttl=...)` keyed on (zone, date); retry with backoff on 429/5xx; explicit "DA prices not yet published for this date" message.

**Verify against live data:** the exact node-`type`/zone filter that yields the intended pricing-node set; timezone handling (EPT + DST days with 23 or 25 hourly intervals).

---

## 4. Inputs (Objective 2)

| Field | Type | Unit | Role |
|---|---|---|---|
| Transmission Zone | dropdown | — | Data-scope selector for Objective 1. Not plotted, not in any formula. |
| LMP Strike (L) | integer input | $/MWh | Dispatch threshold. Plotted as a dashed line (always). Drives the dispatch set. |
| ESA Strike (E) | integer input | $/MWh | Contracted client billing rate. Used in Revenue/Spread/Profit. Plotted only when toggle on. |
| Show ESA Strike | toggle | — | Draws the ESA line or not. Does **not** affect Revenue either way. |
| LCOE Strike | integer input | $/MWh | Engine levelized cost. Used in Cost/Spread/Profit. **Never plotted.** |
| Engine Prime Power | integer input | MW | Nameplate capacity. |
| Building Load | calculated, non-editable | MW | = Prime Power × 75%. Capacity basis for Revenue/Cost/Profit. |

UI: left sidebar. Zone dropdown populated from `config.py`; numeric inputs with min/max guards; Building Load shown read-only.

---

## 5. Calculations (Objective 4)

Let `P_i` = DA LMP for hour i; `L` = LMP Strike; `E` = ESA Strike; `BL` = Building Load.

**Step 1 — Dispatch hours:** `D = { i : P_i > L }`, `Hours = count(D)`.
**Step 2 — Exposure:** `Exposure = (1 / Hours) × Σ P_i for i in D` [$/MWh]. (Only defined when Hours > 0.)
**Step 3 — Savings:** `Savings = Exposure − L` [$/MWh]. A rate — **not** multiplied by Hours or Building Load.
**Step 4 — Dollars:**
- `Revenue = E × Hours × BL` [$]
- `Cost = LCOE × Hours × BL` [$]
- `Spread = E − LCOE` [$/MWh]
- `Profit = Spread × Hours × BL` [$]

**Edge cases:** Hours = 0 (no hour above strike) → Exposure/Savings undefined, all dollar figures = 0, suppress the Exposure line; partial day (< 24 points); DST 23-/25-hour days. Unit tests cover each on CSV fixtures.

*(v2 will layer a feasibility filter — min run hours, fuel cap, startup — that marks which of these dispatch hours are actually runnable. v1 does not.)*

---

## 6. Visualization & display (Objective 3 + Display)

- **DA LMP as a step curve** — `line_shape='vh'` in Plotly (hourly-cleared prices render as flat blocks, not interpolated). **No shaded fill regions.**
- **Horizontal dashed lines**, each spanning the full x-axis:
  - LMP Strike — always shown.
  - ESA Strike — shown only when "Show ESA Strike" is on.
  - Exposure — shown only when Hours > 0.
  - LCOE Strike — **never** plotted.
- **Metric cards:** Revenue, Cost, Profit (in $), updating live as the day's data streams in.
- **Savings** displayed separately in **$/MWh** (a rate, not a dollar total).
- **Hours** and **Exposure** shown as supporting figures beneath the cards.
- **Empty/again states:** clear messaging when Hours = 0 or data isn't published yet.

---

## 7. Phased build order

**Phase 0 — Setup.** Repo, venv, `requirements.txt`, `secrets.toml` for the key, `config.py` (zones, 0.75 load factor, aggregation toggle). *Exit:* stub runs.

**Phase 1 — Data layer.** API client with paging/retry, zone filter, hourly averaging, CSV fallback, caching. *Exit:* zone + date → validated hourly series, verified against a manual Data Miner CSV for one day.

**Phase 2 — Inputs.** Sidebar with the full parameter table incl. read-only Building Load. *Exit:* inputs flow into state.

**Phase 3 — Calculations.** Dispatch set + exposure/savings/revenue/cost/spread/profit, with unit tests on the Section 5 edge cases. *Exit:* correct figures on hand-checked fixtures.

**Phase 4 — Visualization.** Step chart, three dashed lines with toggle/conditional logic, metric cards + Savings rate + supporting figures, empty states. *Exit:* end-to-end run on live data for one zone.

**Phase 5 — Hardening.** Error handling (no data yet, API down, DST days), input validation, README, optional deploy (Streamlit Community Cloud, key as secret). *Exit:* clean runs across several zones/dates; secret not in repo.

**Phase 6 (v2) — Feasibility constraints.** Min run hours, fuel cap, startup trigger/cost; mark feasible vs. infeasible dispatch hours; optional best-window view. Separate milestone.

---

## 8. Risks & open items

| Item | Impact | Handling |
|---|---|---|
| Zone aggregation: simple avg vs. zonal node | Wrong price series | Config toggle; validate vs. PJM zonal figure in Phase 1 |
| Exact zone/node-type API filters | Wrong node set | Verify against a manual CSV in Phase 1 |
| DA data not yet published for target day | Confusing empty app | Explicit "not published until ~13:30 ET" message |
| DST 23/25-hour days | Off-by-one in hourly logic | Fixtures for both; handle in loader |
| API rate limits / paging | Failed/partial loads | Backoff + paging + cache; CSV fallback |
| Building Load 75% hardcoded | Breaks if factor varies by site | Constant in v1; promote to input only if needed |

---

## 9. Rough effort estimate

Solo build, Streamlit-familiar: Phase 0–1 ≈ 1 day (API paging/zone-filter verification is the unknown), Phase 2 ≈ half day, Phase 3 ≈ half day (now simpler — no optimizer), Phase 4 ≈ half day, Phase 5 ≈ half day. **~3 focused days to a solid v1.** The largest schedule risk is Data Miner filter/paging behavior — validate it first. v2 constraints are a separate ~1–1.5 day effort.

10. v2 — Dispatch Optimizer tab

Delivery: a second Streamlit tab (st.tabs) added on top of v1. Tab 1 = the existing v1 dashboard, unchanged. Tab 2 = this optimizer. Shared inputs (zone, LMP Strike, ESA Strike, LCOE Strike, Prime Power) are reused; Building Load stays Prime Power × 75%, constant.

What it adds over v1: v1 counts every hour above the strike. v2 applies real operating limits and reports the schedule you can actually run and the profit net of startup cost — plus which eligible hours were skipped and why.

Honest caveat baked into the design: with ESA and load as single values, every eligible hour carries the same margin (ESA − LCOE) × Building Load. So selection reduces to "maximize feasible run-hours within the fuel cap while clearing startup cost" — the LMP curve sets eligibility only, not which hours are more valuable. The optimizer is intentionally simple; its worth is feasibility + net-of-startup reporting, not price-shape optimization. (If ESA or load ever become hourly series, this tab's selection logic becomes a genuine per-hour optimization with no UI change.)

New inputs (Tab 2)
Field	Type	Unit	Role
Dispatch mode	toggle	—	Single window (one contiguous run) or Multi-window (multiple runs allowed).
Min run hours	integer	h	A run shorter than this can't be dispatched.
Max run hours	integer	h	Caps the length of any single run.
Startup cost	number	$/start	Fixed cost per engine start; subtracted from profit.
Fuel cap	number	MWh/day	Max total dispatched energy per day.
Logic

Let m = (ESA − LCOE) × BL be the constant $/hour margin; BL = Building Load.

Reuse v1's loader → hourly avg DA LMP series.
Eligible hours: LMP > LMP Strike. Group into maximal contiguous runs.
Per-run feasibility: drop runs shorter than Min run hours; cap each run's length at Max run hours.
Fuel cap → hour cap: H_max = floor(Fuel cap / BL) total dispatched hours.
Selection:
Single window: pick the run maximizing m × min(len, Max run, H_max) − Startup, requiring len ≥ Min run and net > 0. Tie-break earliest.
Multi-window: choose a set of feasible runs to maximize m × (total hours ≤ H_max) − starts × Startup, dropping any run that can't cover its own startup. Greedy-by-length / small DP over ≤24 hours.
Net profit: m × TotalDispatchedHours − Starts × Startup.
Outputs (Tab 2)
Same DA LMP step chart, plus an on/off strip beneath it marking dispatched hours (respects the spec's "no shaded fill regions" rule — markers/strip, not shading).
Metric cards: Net Profit (after startup), Gross Profit, Dispatched Hours, Number of Starts, Fuel Used vs. Cap.
Skipped-hours callout: eligible hours not run, with reason (below Min run / fuel exhausted / didn't clear startup).
Test fixtures

Longest-run pick (single mode); two-peak day (multi takes both if fuel allows, drops the smaller when fuel-limited); fuel cap shorter than the longest run (truncates); run shorter than Min run (no dispatch); lone spike that can't clear startup (skipped).