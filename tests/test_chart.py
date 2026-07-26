"""Tests for chart.build_lmp_figure (plan.md §6 visualization rules)."""
from __future__ import annotations

import pandas as pd

from chart import build_lmp_figure


def _series() -> pd.DataFrame:
    return pd.DataFrame({"hour_ending": [1, 2, 3], "avg_da_lmp": [30.0, 50.0, 70.0]})


def _line_ys(fig) -> list[float]:
    """Y-values of the horizontal dashed reference lines (add_hline shapes)."""
    return [s.y0 for s in fig.layout.shapes]


def test_main_trace_is_a_vh_step_over_the_series():
    fig = build_lmp_figure(_series(), lmp_strike=40)
    trace = fig.data[0]
    assert trace.line.shape == "vh"  # hourly-cleared prices as flat blocks
    assert list(trace.x) == [1, 2, 3]
    assert list(trace.y) == [30.0, 50.0, 70.0]


def test_main_trace_has_no_fill():
    fig = build_lmp_figure(_series(), lmp_strike=40)
    assert fig.data[0].fill in (None, "none")  # no shaded regions


def test_lmp_strike_line_always_present_and_dashed():
    fig = build_lmp_figure(_series(), lmp_strike=40)
    assert 40 in _line_ys(fig)
    assert all(s.line.dash == "dash" for s in fig.layout.shapes)


def test_esa_line_only_when_toggled_on():
    on = build_lmp_figure(_series(), lmp_strike=40, esa_strike=60, show_esa=True)
    off = build_lmp_figure(_series(), lmp_strike=40, esa_strike=60, show_esa=False)
    assert 60 in _line_ys(on)
    assert 60 not in _line_ys(off)


def test_exposure_line_only_when_defined():
    with_exp = build_lmp_figure(_series(), lmp_strike=40, exposure=55.0)
    without = build_lmp_figure(_series(), lmp_strike=40, exposure=None)
    assert 55.0 in _line_ys(with_exp)
    assert _line_ys(without) == [40]  # only the LMP strike line


def test_lcoe_is_never_plotted():
    # Even with everything else on, only LMP + ESA + Exposure = 3 lines.
    fig = build_lmp_figure(
        _series(), lmp_strike=40, esa_strike=60, exposure=55.0, show_esa=True,
        lcoe_strike=30,  # accepted but must NOT appear on the chart
    )
    assert len(fig.layout.shapes) == 3
    assert 30 not in _line_ys(fig)
