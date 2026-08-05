# v2 Dispatch Optimizer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a second Streamlit tab that applies real operating limits (min/max run, startup cost, fuel cap) to v1's hourly DA LMP series and reports the profit-maximizing schedule net of startup cost, plus which eligible hours were skipped and why.

**Architecture:** A pure `core/optimizer.py` module (no Streamlit) does all feasibility + selection, mirroring `core/metrics.py`. `chart.py` gains a dispatch-strip overlay. `app.py` wraps its body in `st.tabs`; Tab 1 is the untouched v1 dashboard, Tab 2 is the optimizer. Selection uses the uniform-margin insight: every dispatched hour is worth `m = (ESA − LCOE) × BL`, so maximize feasible hours (up to the fuel-cap hour budget) with the fewest starts, including a run only if it clears its startup.

**Tech Stack:** Python 3.13, Streamlit, Plotly, pandas, pytest.

**Spec:** `docs/superpowers/specs/2026-07-30-dispatch-optimizer-design.md`

**Note on the test environment:** the project's `.venv` sits under iCloud and can stall. Run tests with `.venv/bin/python -m pytest ...` (avoid `source .venv/bin/activate`, which can hang). If it stalls, a clean local venv works: `python3 -m venv /tmp/davenv && /tmp/davenv/bin/pip install -r requirements.txt && /tmp/davenv/bin/python -m pytest -q`.

---

## File Structure

- **Create `core/optimizer.py`** — `Run`, `OptimizerResult`, `eligible_runs`, `optimize`, and private selection/assembly helpers. Pure logic.
- **Create `tests/test_optimizer.py`** — unit tests for the above.
- **Modify `chart.py`** — add `add_dispatch_strip(fig, dispatched_mask)`.
- **Modify `tests/test_chart.py`** — add a strip test.
- **Modify `app.py`** — extract `load_series_or_message`, wrap body in `st.tabs`, add `render_optimizer`.
- **Create `tests/test_app_tabs.py`** — AppTest smoke that both tabs render.

---

## Task 1: `Run` dataclass + `eligible_runs`

**Files:**
- Create: `core/optimizer.py`
- Test: `tests/test_optimizer.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_optimizer.py
"""Tests for core.optimizer (plan.md section 10)."""
from __future__ import annotations

from core.optimizer import Run, eligible_runs


def test_eligible_runs_are_maximal_contiguous_blocks_above_strike():
    # strike 40: hours(0-based) 1,2 and 4 and 6,7,8 are > 40
    lmps = [30, 50, 70, 40, 45, 20, 60, 65, 62, 10]
    runs = eligible_runs(lmps, 40)
    assert runs == [Run(1, 2), Run(4, 4), Run(6, 8)]


def test_run_length():
    assert Run(6, 8).length == 3


def test_no_eligible_runs_when_nothing_clears_strike():
    assert eligible_runs([10, 20, 30], 40) == []


def test_trailing_run_reaches_end_of_day():
    assert eligible_runs([10, 50, 60], 40) == [Run(1, 2)]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_optimizer.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'core.optimizer'`

- [ ] **Step 3: Write minimal implementation**

```python
# core/optimizer.py
"""Dispatch optimizer for v2 (plan.md section 10). Pure logic, no Streamlit.

Applies operating limits (min/max run, startup cost, fuel cap) to v1's hourly
DA LMP series and selects the schedule that maximizes profit net of startup.
See docs/superpowers/specs/2026-07-30-dispatch-optimizer-design.md.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from core.metrics import building_load


@dataclass(frozen=True)
class Run:
    """A maximal contiguous block of eligible hours (LMP > strike)."""

    start: int  # first hour index (0-based)
    end: int    # last hour index (inclusive)

    @property
    def length(self) -> int:
        return self.end - self.start + 1


def eligible_runs(lmps: Sequence[float], lmp_strike: float) -> list[Run]:
    """Maximal contiguous blocks where LMP > lmp_strike (strict, like v1)."""
    runs: list[Run] = []
    start: int | None = None
    for i, p in enumerate(lmps):
        if p > lmp_strike:
            if start is None:
                start = i
        elif start is not None:
            runs.append(Run(start, i - 1))
            start = None
    if start is not None:
        runs.append(Run(start, len(lmps) - 1))
    return runs
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_optimizer.py -q`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add core/optimizer.py tests/test_optimizer.py
git commit -m "Optimizer: Run dataclass and eligible_runs"
```

---

## Task 2: `OptimizerResult` + `optimize` guards (nothing-dispatched paths)

**Files:**
- Modify: `core/optimizer.py`
- Test: `tests/test_optimizer.py`

- [ ] **Step 1: Write the failing test**

```python
# add to tests/test_optimizer.py
from core.optimizer import OptimizerResult, optimize


def _opt(lmps, **kw):
    base = dict(
        lmp_strike=40, esa=60, lcoe=30, prime_power=10, mode="multi",
        min_run=1, max_run=24, startup_cost=0.0, fuel_cap=1_000_000.0,
    )
    base.update(kw)
    return optimize(lmps, **base)


def test_no_positive_margin_dispatches_nothing():
    # esa <= lcoe -> m <= 0
    r = _opt([50, 60, 70], esa=30, lcoe=30)
    assert r.dispatched_hours == 0
    assert r.starts == 0
    assert r.net_profit == 0.0
    assert r.dispatched_mask == [False, False, False]
    assert all(reason == "no positive margin" for _, reason in r.skipped)


def test_zero_fuel_budget_dispatches_nothing():
    # fuel_cap < BL (BL = 10*0.75 = 7.5) -> H_max = 0
    r = _opt([50, 60, 70], fuel_cap=5.0)
    assert r.dispatched_hours == 0
    assert all(reason == "no fuel budget" for _, reason in r.skipped)


def test_no_eligible_hours_dispatches_nothing():
    r = _opt([10, 20, 30])
    assert r.dispatched_hours == 0
    assert r.skipped == []  # no eligible runs to report
    assert r.margin_per_hour == (60 - 30) * 7.5
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_optimizer.py -q`
Expected: FAIL with `ImportError: cannot import name 'OptimizerResult'`

- [ ] **Step 3: Write minimal implementation**

Add to `core/optimizer.py` (imports at top, then the dataclass and function):

```python
from math import floor

# Skip-reason taxonomy (fixed strings)
BELOW_MIN_RUN = "run shorter than Min run"
CAPPED_MAX_RUN = "capped by Max run"
FUEL_EXHAUSTED = "fuel budget exhausted"
NO_CLEAR_STARTUP = "didn't clear startup cost"
NOT_SELECTED_SINGLE = "not selected (single-window mode)"
NO_MARGIN = "no positive margin"
NO_FUEL = "no fuel budget"


@dataclass(frozen=True)
class OptimizerResult:
    net_profit: float
    gross_profit: float
    dispatched_hours: int
    starts: int
    fuel_used: float
    fuel_cap: float
    margin_per_hour: float
    dispatched_mask: list[bool]
    runs: list[Run]                 # selected (possibly truncated) runs
    skipped: list[tuple[Run, str]]  # eligible runs not (fully) dispatched + reason


def optimize(
    lmps: Sequence[float],
    *,
    lmp_strike: float,
    esa: float,
    lcoe: float,
    prime_power: float,
    mode: str,
    min_run: int,
    max_run: int,
    startup_cost: float,
    fuel_cap: float,
) -> OptimizerResult:
    """Profit-maximizing dispatch schedule under operating limits."""
    n = len(lmps)
    bl = building_load(prime_power)
    m = (esa - lcoe) * bl
    runs = eligible_runs(lmps, lmp_strike)
    h_max = floor(fuel_cap / bl) if bl > 0 else 0

    def nothing(reason_for_all: str | None = None) -> OptimizerResult:
        skipped = [
            (r, reason_for_all or (BELOW_MIN_RUN if r.length < min_run else NO_CLEAR_STARTUP))
            for r in runs
        ]
        return OptimizerResult(
            net_profit=0.0, gross_profit=0.0, dispatched_hours=0, starts=0,
            fuel_used=0.0, fuel_cap=fuel_cap, margin_per_hour=m,
            dispatched_mask=[False] * n, runs=[], skipped=skipped,
        )

    if m <= 0:
        return nothing(NO_MARGIN)
    if h_max <= 0:
        return nothing(NO_FUEL)

    # Selection added in later tasks; for now nothing beyond the guards.
    return nothing()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_optimizer.py -q`
Expected: PASS (7 passed)

- [ ] **Step 5: Commit**

```bash
git add core/optimizer.py tests/test_optimizer.py
git commit -m "Optimizer: OptimizerResult and dispatch-nothing guards"
```

---

## Task 3: Single-window selection + result assembly

**Files:**
- Modify: `core/optimizer.py`
- Test: `tests/test_optimizer.py`

- [ ] **Step 1: Write the failing test**

```python
# add to tests/test_optimizer.py
from core.optimizer import CAPPED_MAX_RUN, BELOW_MIN_RUN, NOT_SELECTED_SINGLE


def test_single_picks_the_more_profitable_run():
    # strike 40: run A = hours 1-2 (len 2), run B = hours 4-7 (len 4). Single picks B.
    lmps = [10, 50, 60, 10, 55, 65, 62, 58, 10]
    r = _opt(lmps, mode="single", startup_cost=0.0)
    assert r.starts == 1
    assert r.dispatched_hours == 4
    assert r.runs == [Run(4, 7)]
    assert r.dispatched_mask == [False, False, False, False, True, True, True, True, False]
    # unpicked eligible run A reported as not-selected
    assert (Run(1, 2), NOT_SELECTED_SINGLE) in r.skipped


def test_single_caps_run_at_max_run_and_reports_leftover():
    lmps = [10, 50, 55, 60, 65, 70]  # one run hours 1-5 (len 5)
    r = _opt(lmps, mode="single", max_run=3, startup_cost=0.0)
    assert r.dispatched_hours == 3
    assert r.runs == [Run(1, 3)]
    assert (Run(4, 5), CAPPED_MAX_RUN) in r.skipped


def test_single_run_shorter_than_min_run_is_skipped():
    lmps = [10, 50, 60, 10]  # one run len 2
    r = _opt(lmps, mode="single", min_run=3)
    assert r.dispatched_hours == 0
    assert (Run(1, 2), BELOW_MIN_RUN) in r.skipped


def test_single_spike_that_cannot_clear_startup_is_skipped():
    # one 1-hour run, m = (60-30)*7.5 = 225; startup 1000 > 225 -> net negative -> skip
    lmps = [10, 50, 10]
    r = _opt(lmps, mode="single", startup_cost=1000.0)
    assert r.dispatched_hours == 0
    assert r.net_profit == 0.0


def test_single_accounting_and_fuel():
    lmps = [10, 50, 60, 62, 10]  # run hours 1-3 (len 3)
    r = _opt(lmps, mode="single", startup_cost=100.0)
    m = (60 - 30) * 7.5  # 225 per hour
    assert r.gross_profit == m * 3
    assert r.net_profit == m * 3 - 100.0
    assert r.fuel_used == 3 * 7.5
    assert r.fuel_used <= r.fuel_cap
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_optimizer.py -q`
Expected: FAIL (single mode still returns nothing / ImportError on CAPPED_MAX_RUN if not exported — it is defined in Task 2)

- [ ] **Step 3: Write minimal implementation**

In `core/optimizer.py`, replace the `# Selection added in later tasks` block at the end of `optimize` with candidate computation + dispatch + assembly, and add the helpers below:

```python
    usable = [min(r.length, max_run) for r in runs]
    candidates = [i for i, r in enumerate(runs) if usable[i] >= min_run]
    if not candidates:
        return nothing()

    if mode == "single":
        dispatch = _select_single(usable, candidates, m, min_run, startup_cost, h_max)
    else:
        dispatch = _select_multi(usable, candidates, m, min_run, startup_cost, h_max)

    if not dispatch:
        return nothing()

    return _assemble(n, runs, usable, dispatch, m, bl, fuel_cap, mode, min_run, h_max, startup_cost)
```

Add these module-level helpers:

```python
def _select_single(usable, candidates, m, min_run, startup, h_max):
    """Pick the single candidate run with the highest positive net."""
    best_i, best_net = None, 0.0
    for i in candidates:
        hours = min(usable[i], h_max)
        if hours < min_run:
            continue  # fuel budget can't cover this run's min run
        net = m * hours - startup
        if net > best_net:  # strict -> earliest wins ties (candidates are time-ordered)
            best_net, best_i = net, i
    if best_i is None:
        return []
    return [(best_i, min(usable[best_i], h_max))]


def _assemble(n, runs, usable, dispatch, m, bl, fuel_cap, mode, min_run, h_max, startup):
    hours_by_i = dict(dispatch)
    mask = [False] * n
    selected: list[Run] = []
    for i, h in dispatch:
        r = runs[i]
        for j in range(r.start, r.start + h):
            mask[j] = True
        selected.append(Run(r.start, r.start + h - 1))

    dispatched_hours = sum(h for _, h in dispatch)
    starts = len(dispatch)
    gross = m * dispatched_hours
    net = gross - starts * startup
    fuel_used = dispatched_hours * bl
    fuel_full = dispatched_hours >= h_max

    skipped: list[tuple[Run, str]] = []
    for i, r in enumerate(runs):
        h = hours_by_i.get(i, 0)
        if h == 0:
            if r.length < min_run:
                skipped.append((r, BELOW_MIN_RUN))
            elif mode == "single":
                skipped.append((r, NOT_SELECTED_SINGLE))
            elif fuel_full:
                skipped.append((r, FUEL_EXHAUSTED))
            else:
                skipped.append((r, NO_CLEAR_STARTUP))
        elif h < r.length:
            leftover = Run(r.start + h, r.end)
            reason = CAPPED_MAX_RUN if h == usable[i] else FUEL_EXHAUSTED
            skipped.append((leftover, reason))

    return OptimizerResult(
        net_profit=net, gross_profit=gross, dispatched_hours=dispatched_hours,
        starts=starts, fuel_used=fuel_used, fuel_cap=fuel_cap, margin_per_hour=m,
        dispatched_mask=mask, runs=selected, skipped=skipped,
    )
```

Add a temporary stub so multi mode does not crash before Task 4:

```python
def _select_multi(usable, candidates, m, min_run, startup, h_max):
    return []  # implemented in Task 4
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_optimizer.py -q`
Expected: PASS (12 passed)

- [ ] **Step 5: Commit**

```bash
git add core/optimizer.py tests/test_optimizer.py
git commit -m "Optimizer: single-window selection and result assembly"
```

---

## Task 4: Multi-window selection (exhaustive)

**Files:**
- Modify: `core/optimizer.py`
- Test: `tests/test_optimizer.py`

- [ ] **Step 1: Write the failing test**

```python
# add to tests/test_optimizer.py
from core.optimizer import FUEL_EXHAUSTED


def test_multi_takes_both_peaks_when_fuel_allows():
    # two runs: hours 1-2 and 5-7. Plenty of fuel, zero startup.
    lmps = [10, 50, 60, 10, 10, 55, 65, 62, 10]
    r = _opt(lmps, mode="multi", startup_cost=0.0)
    assert r.starts == 2
    assert r.dispatched_hours == 5
    assert sorted(r.runs, key=lambda x: x.start) == [Run(1, 2), Run(5, 7)]


def test_multi_drops_smaller_peak_when_fuel_limited():
    # BL = 7.5; fuel_cap 30 -> H_max = floor(30/7.5) = 4 hours total.
    # Runs len 2 (hours 1-2) and len 4 (hours 5-8). Best: take the 4-run (4h, 1 start).
    lmps = [10, 50, 60, 10, 10, 55, 65, 62, 58, 10]
    r = _opt(lmps, mode="multi", startup_cost=100.0, fuel_cap=30.0)
    assert r.dispatched_hours == 4
    assert r.starts == 1
    assert r.runs == [Run(5, 8)]
    assert (Run(1, 2), FUEL_EXHAUSTED) in r.skipped


def test_multi_excludes_run_that_cannot_clear_startup():
    # one big run (len 4, hours 1-4) worth m*4, and a 1-hour spike (hour 6).
    # startup so high the spike alone is net-negative -> excluded.
    lmps = [10, 55, 60, 62, 58, 10, 50, 10]
    r = _opt(lmps, mode="multi", startup_cost=500.0)
    m = (60 - 30) * 7.5  # 225/h
    # big run net = 225*4 - 500 = 400 (>0). Adding spike: +225 - 500 = -275 -> excluded.
    assert r.runs == [Run(1, 4)]
    assert r.starts == 1
    assert (Run(6, 6), NO_CLEAR_STARTUP) in r.skipped


def test_multi_net_equals_gross_minus_starts_times_startup():
    lmps = [10, 50, 60, 10, 55, 65, 10]
    r = _opt(lmps, mode="multi", startup_cost=50.0)
    assert r.net_profit == r.gross_profit - r.starts * 50.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_optimizer.py -q`
Expected: FAIL (multi returns nothing; dispatched_hours == 0)

- [ ] **Step 3: Write minimal implementation**

Replace the `_select_multi` stub in `core/optimizer.py` with:

```python
from itertools import combinations


def _select_multi(usable, candidates, m, min_run, startup, h_max):
    """Exhaustive: the subset of candidate runs with the highest net profit."""
    best_net, best_subset = 0.0, ()  # empty subset -> net 0 baseline
    for k in range(1, len(candidates) + 1):
        for subset in combinations(candidates, k):  # k asc, lexicographic -> fewest starts, earliest wins ties
            if min_run * k > h_max:
                continue  # cannot give every run its min run within the fuel budget
            dispatched = min(sum(usable[i] for i in subset), h_max)
            net = m * dispatched - k * startup
            if net > best_net:
                best_net, best_subset = net, subset
    if not best_subset:
        return []
    return _allocate(best_subset, usable, h_max, min_run)


def _allocate(subset, usable, h_max, min_run):
    """Give each run its min run, then top up earliest-first up to usable."""
    subset = sorted(subset)
    total = min(sum(usable[i] for i in subset), h_max)
    hours = {i: min_run for i in subset}
    remaining = total - min_run * len(subset)
    for i in subset:
        add = min(usable[i] - min_run, remaining)
        hours[i] += add
        remaining -= add
        if remaining <= 0:
            break
    return [(i, hours[i]) for i in subset]
```

Move the `from itertools import combinations` line up to the module's import block (top of file) rather than inline, to keep imports together.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_optimizer.py -q`
Expected: PASS (16 passed)

- [ ] **Step 5: Commit**

```bash
git add core/optimizer.py tests/test_optimizer.py
git commit -m "Optimizer: exhaustive multi-window selection"
```

---

## Task 5: Fuel-cap truncation within a selected run

**Files:**
- Test: `tests/test_optimizer.py` (behavior already implemented; this locks it in)

- [ ] **Step 1: Write the failing test**

```python
# add to tests/test_optimizer.py
def test_multi_truncates_a_single_run_to_the_fuel_budget():
    # one run len 5 (hours 1-5); BL 7.5; fuel_cap 30 -> H_max 4. Dispatch 4, leftover 1h fuel-exhausted.
    lmps = [10, 50, 55, 60, 65, 70, 10]
    r = _opt(lmps, mode="multi", fuel_cap=30.0, startup_cost=0.0)
    assert r.dispatched_hours == 4
    assert r.runs == [Run(1, 4)]
    assert (Run(5, 5), FUEL_EXHAUSTED) in r.skipped
    assert r.fuel_used == 4 * 7.5
```

- [ ] **Step 2: Run test to verify it passes immediately (regression guard)**

Run: `.venv/bin/python -m pytest tests/test_optimizer.py::test_multi_truncates_a_single_run_to_the_fuel_budget -q`
Expected: PASS (assembly + allocation already handle truncation)

If it FAILS, fix `_allocate`/`_assemble` before continuing — do not modify the test.

- [ ] **Step 3: Commit**

```bash
git add tests/test_optimizer.py
git commit -m "Optimizer: lock in fuel-cap truncation behavior"
```

---

## Task 6: Chart dispatch strip

**Files:**
- Modify: `chart.py`
- Test: `tests/test_chart.py`

- [ ] **Step 1: Write the failing test**

```python
# add to tests/test_chart.py
from chart import add_dispatch_strip


def _strip_trace(fig):
    for tr in fig.data:
        if (tr.name or "") == "Dispatched":
            return tr
    raise AssertionError("no dispatch strip trace found")


def test_dispatch_strip_marks_only_dispatched_hours():
    fig = build_lmp_figure(_series(), lmp_strike=40)  # _series() = HE 1,2,3
    add_dispatch_strip(fig, [False, True, True])
    strip = _strip_trace(fig)
    assert list(strip.x) == [2, 3]  # hour_ending values that are dispatched
    assert "ef4444" in str(strip.marker.color).lower()  # red


def test_dispatch_strip_empty_when_nothing_dispatched():
    fig = build_lmp_figure(_series(), lmp_strike=40)
    add_dispatch_strip(fig, [False, False, False])
    assert list(_strip_trace(fig).x) == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_chart.py -q`
Expected: FAIL with `ImportError: cannot import name 'add_dispatch_strip'`

- [ ] **Step 3: Write minimal implementation**

Add to `chart.py` (uses the existing `_DISPATCH_COLOR` and `go` import):

```python
def add_dispatch_strip(fig: go.Figure, dispatched_mask: list[bool]) -> go.Figure:
    """Overlay an on/off strip beneath the chart marking dispatched hours.

    Hours are 1-based (hour_ending), matching build_lmp_figure's x-axis. The
    strip lives in its own band under the price plot (no shaded fill regions).
    """
    on = [h for h, d in enumerate(dispatched_mask, start=1) if d]
    fig.add_trace(
        go.Scatter(
            x=on,
            y=[0] * len(on),
            mode="markers",
            marker={"symbol": "square", "size": 14, "color": _DISPATCH_COLOR},
            name="Dispatched",
            yaxis="y2",
            hovertemplate="HE %{x}: dispatched<extra></extra>",
        )
    )
    fig.update_layout(
        yaxis={"domain": [0.16, 1.0]},
        yaxis2={
            "domain": [0.0, 0.08],
            "range": [-1, 1],
            "fixedrange": True,
            "showticklabels": False,
            "showgrid": False,
            "zeroline": False,
        },
    )
    return fig
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_chart.py -q`
Expected: PASS (existing chart tests + 2 new)

- [ ] **Step 5: Commit**

```bash
git add chart.py tests/test_chart.py
git commit -m "Chart: dispatch strip overlay for the optimizer tab"
```

---

## Task 7: Extract `load_series_or_message` and wrap the app in tabs

**Files:**
- Modify: `app.py`
- Test: `tests/test_app_tabs.py` (create)

This refactor must keep Tab 1 behavior identical. `render_series` currently inlines the source/empty/error guards (roughly `app.py` lines 113-138); extract them into a helper both tabs call.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_app_tabs.py
"""Smoke tests: both tabs render and the app is gated + tabbed.

Hermetic: we pre-seed the Source radio to "CSV export" (via its session_state
key) so no live PJM fetch happens during the test.
"""
from __future__ import annotations

from streamlit.testing.v1 import AppTest


def _run():
    at = AppTest.from_file("app.py")
    at.secrets["APP_PASSWORD"] = "pw"
    at.session_state["source"] = "CSV export"  # no live fetch (no upload -> no data)
    at.run(timeout=15)
    at.text_input[0].set_value("pw").run(timeout=15)  # unlock the gate
    return at


def test_app_renders_both_tab_bodies():
    at = _run()
    subs = [s.value for s in at.subheader]
    assert "Day-Ahead LMP" in subs        # Tab 1 body
    assert "Dispatch optimizer" in subs   # Tab 2 body


def test_app_unlocks_without_exception():
    at = _run()
    assert not at.exception
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_app_tabs.py -q`
Expected: FAIL (`at.tabs` empty / labels missing — no tabs yet)

- [ ] **Step 3: Write minimal implementation**

First, in `sidebar_inputs`, add `key="source"` to the existing Source radio so tests can pre-seed it and the choice persists across reruns:

```python
    source = st.sidebar.radio(
        "Source", ["Live PJM API", "CSV export"], horizontal=True, key="source"
    )
```

In `app.py`, add the shared helper (place it just above `render_series`):

```python
def load_series_or_message(inp: dict):
    """Load the hourly series for the shared inputs, or render a message and
    return None. Used by both tabs so their empty/error handling is identical.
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
```

Then replace the body of `render_series` (the guard block through the `series.empty` check) so it delegates to the helper:

```python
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
    # ... (rest of render_series is unchanged: caption, build_lmp_figure,
    #      st.plotly_chart, render_metrics, and the "Hourly series" expander)
```

Update `main()` to use tabs:

```python
def main() -> None:
    auth.require_password()

    st.title("⚡ DA Dashboard")
    st.caption("PJM Day-Ahead LMP exposure, savings, and profit vs. ESA contract")

    inputs = sidebar_inputs()

    tab_dashboard, tab_optimizer = st.tabs(["Dashboard", "Dispatch optimizer"])
    with tab_dashboard:
        st.subheader("Day-Ahead LMP")
        render_series(inputs)
    with tab_optimizer:
        render_optimizer(inputs)
```

Add a temporary stub so the app imports before Task 8:

```python
def render_optimizer(inp: dict) -> None:
    st.subheader("Dispatch optimizer")  # implemented in Task 8
```

- [ ] **Step 4: Run tests to verify they pass (and v1 unaffected)**

Run: `.venv/bin/python -m pytest tests/test_app_tabs.py tests/test_chart.py tests/test_metrics.py -q`
Expected: PASS (tabs present; existing tests still green)

- [ ] **Step 5: Commit**

```bash
git add app.py tests/test_app_tabs.py
git commit -m "App: extract load_series_or_message and add tabs (Tab 1 unchanged)"
```

---

## Task 8: `render_optimizer` — inputs, compute, chart, cards, callout

**Files:**
- Modify: `app.py`
- Test: `tests/test_app_tabs.py`

- [ ] **Step 1: Write the failing test**

```python
# add to tests/test_app_tabs.py
def test_optimizer_tab_shows_its_inputs():
    # The optimizer input widgets render before the data load, so this is
    # hermetic (no data needed). Proves render_optimizer's body executed.
    at = _run()
    labels = [n.label for n in at.number_input]
    assert "Fuel cap (MWh/day)" in labels
    assert "Min run (h)" in labels
    assert not at.exception
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_app_tabs.py::test_optimizer_tab_shows_its_inputs -q`
Expected: FAIL (stub renders no optimizer inputs)

- [ ] **Step 3: Write minimal implementation**

Add imports at the top of `app.py`:

```python
from chart import add_dispatch_strip, build_lmp_figure  # add add_dispatch_strip
from core.optimizer import optimize
```

Replace the `render_optimizer` stub with:

```python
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

    series = load_series_or_message(inp)
    if series is None:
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

    fig = build_lmp_figure(
        series,
        inp["lmp_strike"],
        esa_strike=inp["esa_strike"],
        show_esa=inp["show_esa"],
        show_lcoe=inp["show_lcoe"],
        lcoe_strike=inp["lcoe_strike"],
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
                he = (run.start + 1, run.end + 1)  # 1-based hour-ending labels
                st.write(f"HE {he[0]}–{he[1]}: {reason}")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_app_tabs.py -q`
Expected: PASS (optimizer inputs render, no exception)

- [ ] **Step 5: Commit**

```bash
git add app.py tests/test_app_tabs.py
git commit -m "App: render_optimizer tab (inputs, chart strip, cards, skipped callout)"
```

---

## Task 9: Full-suite verification

**Files:** none (verification only)

- [ ] **Step 1: Run the whole suite**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS (all v1 tests + optimizer + chart + app-tab tests green). If the `.venv` stalls on iCloud, use the clean local venv from the note at the top.

- [ ] **Step 2: Boot the app and eyeball both tabs**

Run: `.venv/bin/python -m streamlit run app.py --server.headless true --server.port 8501`
Then load a zone/date (CSV export of `da_hrl_lmps`, or Live API), unlock with the password, and check: Tab 1 unchanged; Tab 2 shows the strip, cards, and skipped callout. Toggle Single vs Multi-window.

- [ ] **Step 3: Commit any final tweaks, then push the branch**

```bash
git push -u origin feature/dispatch-optimizer
```

---

## Notes for the implementer

- **DRY:** `load_series_or_message` is the single source for data-loading/empty-state handling; both tabs use it. `building_load` and `build_lmp_figure` are reused, not reimplemented.
- **YAGNI:** No per-hour price optimization, no new dependencies, Building Load factor stays 0.75.
- **TDD:** Every optimizer behavior has a test written first. Do not weaken a test to make it pass — fix the code.
- **v1 safety:** Tab 1 code paths (`render_series` tail, `render_metrics`, `sidebar_inputs`, `chart.build_lmp_figure`) are unchanged except for the guard extraction in Task 7, which preserves behavior.
