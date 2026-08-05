"""Tests for chart.build_lmp_figure (plan.md §6 visualization rules)."""
from __future__ import annotations

import pandas as pd

from chart import add_dispatch_strip, build_lmp_figure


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


def test_lcoe_not_plotted_by_default():
    # LCOE is off unless its toggle is on; LMP + ESA + Exposure = 3 lines.
    fig = build_lmp_figure(
        _series(), lmp_strike=40, esa_strike=60, exposure=55.0, show_esa=True,
        lcoe_strike=30,  # provided but toggle off -> not drawn
    )
    assert len(fig.layout.shapes) == 3
    assert 30 not in _line_ys(fig)


def test_lcoe_plotted_when_toggled_on():
    fig = build_lmp_figure(_series(), lmp_strike=40, lcoe_strike=30, show_lcoe=True)
    assert 30 in _line_ys(fig)


def test_all_four_reference_lines_when_everything_on():
    fig = build_lmp_figure(
        _series(), lmp_strike=40, esa_strike=60, exposure=55.0, show_esa=True,
        lcoe_strike=30, show_lcoe=True,
    )
    assert len(fig.layout.shapes) == 4
    assert set(_line_ys(fig)) == {40, 60, 55.0, 30}


def _dispatch_trace(fig):
    """The overlay trace that highlights dispatch hours (> LMP strike)."""
    for tr in fig.data:
        if (tr.name or "").lower().startswith("dispatch"):
            return tr
    raise AssertionError("no dispatch overlay trace found")


def test_dispatch_hours_highlighted_in_red():
    # Only hours strictly above the strike are highlighted; others are gaps.
    fig = build_lmp_figure(_series(), lmp_strike=40)  # 30 no, 50 yes, 70 yes
    ov = _dispatch_trace(fig)
    ys = list(ov.y)
    assert ys[0] is None      # 30 <= 40: not a dispatch hour
    assert ys[1] == 50.0      # 50 > 40
    assert ys[2] == 70.0      # 70 > 40
    assert "ef4444" in str(ov.line.color).lower()  # red


def test_no_dispatch_overlay_when_nothing_clears_strike():
    fig = build_lmp_figure(_series(), lmp_strike=100)  # nothing clears
    ov = _dispatch_trace(fig)
    assert all(v is None for v in ov.y)  # no red segments/points


def test_dispatch_overlay_keeps_step_shape():
    fig = build_lmp_figure(_series(), lmp_strike=40)
    assert _dispatch_trace(fig).line.shape == "vh"


def test_legend_is_shown_so_red_is_labeled():
    fig = build_lmp_figure(_series(), lmp_strike=40)
    assert fig.layout.showlegend is True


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
