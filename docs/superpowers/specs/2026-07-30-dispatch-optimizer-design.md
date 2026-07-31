# v2 Dispatch Optimizer — Design Spec

**Date:** 2026-07-30
**Branch:** `feature/dispatch-optimizer`
**Source requirement:** `plan.md` §10 (v2 — Dispatch Optimizer tab)

## 1. Purpose

Add a second Streamlit tab on top of the untouched v1 dashboard. Where v1
simply counts every hour above the LMP strike, the optimizer applies real
operating limits (min/max run length, startup cost, fuel cap) and reports the
schedule you can actually run, the profit **net of startup cost**, and which
eligible hours were skipped and why.

### Key simplification (uniform margin)

With ESA and load as single values, every dispatched hour earns the same
margin `m = (ESA − LCOE) × BL`. So selection reduces to: **dispatch as many
feasible hours as possible (up to the fuel-cap hour budget) using as few
starts as possible, including a run only if it clears its own startup.** The
LMP curve sets *eligibility* only, not the relative value of hours. (If ESA or
load ever become hourly series, the same selection code becomes a genuine
per-hour optimization with no UI change.)

## 2. Architecture & module boundaries

- **`core/optimizer.py`** — new pure module, zero Streamlit, fully unit-tested
  (mirrors `core/metrics.py`).
  - `eligible_runs(lmps, lmp_strike) -> list[Run]` — maximal contiguous blocks
    where `LMP > lmp_strike` (strict `>`, same rule as v1). `Run` carries its
    start/end hour indices and length.
  - `optimize(lmps, *, lmp_strike, esa, lcoe, prime_power, mode, min_run,
    max_run, startup_cost, fuel_cap) -> OptimizerResult`
  - `OptimizerResult` (frozen dataclass): `net_profit`, `gross_profit`,
    `dispatched_hours`, `starts`, `fuel_used`, `fuel_cap`, `margin_per_hour`,
    `dispatched_mask` (list[bool] over the day's hours), `runs` (selected
    ranges), `skipped` (list of `(hour_range, reason)`).
- **`chart.py`** — add a helper to overlay an on/off **dispatch strip** beneath
  the reused v1 figure (a thin marker row). v1's `build_lmp_figure` is
  unchanged.
- **`app.py`** — wrap the body in `st.tabs(["Dashboard", "Dispatch
  optimizer"])`. **Tab 1 = existing `render_series` / `render_metrics`,
  unchanged.** Tab 2 = new `render_optimizer(inputs)`. Extract the shared
  load/empty-state handling into `load_series_or_message(inputs)` so both tabs
  behave identically (v1 behavior preserved, just de-duplicated). The 5 new
  optimizer inputs live in the Tab 2 body, so v1's sidebar is untouched.

## 3. Optimizer logic

Definitions:

- `BL = prime_power × 0.75` (Building Load, MW).
- `m = (esa − lcoe) × BL` (margin, $/hour).
- `H_max = floor(fuel_cap / BL)` (max total dispatched hours from the fuel cap).
- Eligible runs = maximal contiguous blocks where `LMP > lmp_strike`.
- For run `i`: `usable_i = min(len_i, max_run)`; the run is a **candidate**
  only if `usable_i ≥ min_run` (Min run is a hard floor — confirmed).

**Global guard:** if `m ≤ 0` or `H_max = 0` (or `BL = 0`), dispatch nothing:
net = $0, `dispatched_hours = 0`, `starts = 0`, all eligible hours skipped
with reason "no positive margin" / "no fuel budget".

**Single-window mode:** choose the candidate run maximizing
`m × min(usable_i, H_max) − startup_cost`, requiring `min(usable_i, H_max) ≥
min_run` and net > 0; tie-break earliest. `starts = 1`. If no run qualifies,
dispatch nothing (net $0).

**Multi-window mode (exhaustive — confirmed):** over every subset `S` of
candidate runs (≤ ~12 runs → ≤ ~4096 subsets):

- Feasible iff `Σ_{i∈S} min_run ≤ H_max` (every included run can get at least
  its min run within the fuel budget).
- `dispatched(S) = min(Σ_{i∈S} usable_i, H_max)`.
- `net(S) = m × dispatched(S) − |S| × startup_cost`.
- Pick the subset with max `net(S)`; the empty subset (net $0) is always in
  play, so net is never negative.

Because margin is uniform, *which* hours are dropped when `Σ usable_i > H_max`
does not affect profit — it is a display choice. Display rule: fill runs
earliest-first up to `usable_i`, truncate the latest runs to hit `H_max`,
never below `min_run` for an included run.

**Outputs:** `gross_profit = m × dispatched_hours`;
`net_profit = gross_profit − starts × startup_cost`;
`fuel_used = dispatched_hours × BL`.

## 4. UI (Tab 2)

- `main()`: `auth` → title → `sidebar_inputs()` →
  `tab1, tab2 = st.tabs([...])`. Tab 1 = `render_series(inputs)` unchanged.
- Tab 2 reuses the same cached series (same zone/date/source) via
  `load_series_or_message(inputs)` — no second fetch; identical empty /
  not-published / API-error handling.
- **Tab-2 inputs** (top of the tab, grouped): Dispatch mode
  (`st.segmented_control`: Single window / Multi-window), Min run h, Max run h,
  Startup cost $/start, Fuel cap MWh/day. Validation: `max_run ≥ min_run ≥ 1`,
  `fuel_cap ≥ 0`, `startup_cost ≥ 0` (warn + clamp).
- **Chart:** reuse `build_lmp_figure(series, …)` (DA step + eligible highlight +
  strike lines) and overlay the on/off dispatch strip for `dispatched_mask`.
- **Metric cards** (bordered, matching v1): Net Profit, Gross Profit,
  Dispatched Hours, Starts, Fuel Used vs Cap (e.g. `45 / 60 MWh`).
- **Skipped-hours callout** (expander): each eligible-but-not-run hour block
  with a reason from the fixed taxonomy — *run shorter than Min run · capped by
  Max run · fuel budget exhausted · didn't clear startup cost · not selected
  (single-window mode) · no positive margin*.
- **Empty states:** `m ≤ 0` → "ESA ≤ LCOE (or zero capacity): no positive
  margin, nothing to dispatch"; no eligible hours → "No hour clears the LMP
  strike."

## 5. Edge cases & testing

Pure-module TDD on `optimize(...)`, one behavior per test:

1. Longest-run pick (single) — picks the more profitable run; tie-break earliest.
2. Two-peak day (multi) — both taken when fuel allows; drops the smaller when
   fuel-limited (max hours / fewest starts).
3. Fuel cap < longest run — dispatched hours truncated to `H_max`.
4. Run shorter than Min run — not dispatched (skipped: below-min-run).
5. Lone spike can't clear startup — `m × hours ≤ startup` → skipped.
6. Max-run cap — over-long run capped; overflow hours skipped (capped).
7. `m ≤ 0` (ESA ≤ LCOE) — nothing dispatched, net $0.
8. `H_max = 0` (fuel_cap < BL) — nothing dispatched.
9. No eligible hours — nothing dispatched.
10. Accounting invariants — `net = gross − starts × startup`; `dispatched_mask`
    matches selected runs; `fuel_used = dispatched_hours × BL ≤ fuel_cap`.

Plus: a structural chart test (strip marks the correct hours), and an AppTest
smoke that Tab 2 renders while the existing v1 tests stay green.

## 6. Non-goals (v2 scope)

- No per-hour price-shape optimization (uniform margin makes it moot until ESA
  or load become hourly series).
- No change to v1 dashboard behavior, inputs, or calculations.
- Building Load factor stays a hardcoded 0.75.
