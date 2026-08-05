"""Plotly step chart for the Day-Ahead LMP series (plan.md §6).

Renders DA LMP as a `vh` step curve (no fill) with horizontal dashed reference
lines: LMP Strike (always), ESA Strike (only when toggled on), and Exposure
(only when Hours > 0). LCOE Strike is NEVER plotted.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

_DA_COLOR = "#F97316"        # primary orange — base DA LMP curve
_DISPATCH_COLOR = "#EF4444"  # red — hours above the LMP strike (dispatch)
_LMP_COLOR = "#94A3B8"       # slate — dispatch threshold
_ESA_COLOR = "#22C55E"       # green — contracted billing rate
_EXPOSURE_COLOR = "#EF4444"  # red — realized average when dispatching
_LCOE_COLOR = "#A855F7"      # purple — levelized cost of energy


def build_lmp_figure(
    hourly: pd.DataFrame,
    lmp_strike: float,
    *,
    esa_strike: float | None = None,
    show_esa: bool = False,
    show_lcoe: bool = False,
    exposure: float | None = None,
    lcoe_strike: float | None = None,  # drawn only when show_lcoe is True
    title: str | None = None,
) -> go.Figure:
    """Build the DA LMP step figure with conditional dashed reference lines."""
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=hourly["hour_ending"],
            y=hourly["avg_da_lmp"],
            mode="lines",
            line={"shape": "vh", "color": _DA_COLOR, "width": 2},
            fill=None,
            name="DA LMP",
            hovertemplate="HE %{x}: $%{y:.2f}/MWh<extra></extra>",
        )
    )

    # Overlay dispatch hours (price strictly above the LMP strike) in red so
    # the user can see at a glance which hours should dispatch. Non-dispatch
    # hours are masked to None, breaking the red line into just those blocks.
    dispatch_y = [
        p if p > lmp_strike else None for p in hourly["avg_da_lmp"]
    ]
    fig.add_trace(
        go.Scatter(
            x=hourly["hour_ending"],
            y=dispatch_y,
            mode="lines+markers",
            line={"shape": "vh", "color": _DISPATCH_COLOR, "width": 3},
            marker={"color": _DISPATCH_COLOR, "size": 7},
            connectgaps=False,
            name="Dispatch hour (> LMP Strike)",
            hovertemplate="HE %{x}: $%{y:.2f}/MWh — dispatch<extra></extra>",
        )
    )
    
    fig.add_hline(
        y=lmp_strike,
        line_dash="dash",
        line_color=_LMP_COLOR,
        annotation_text=f"LMP Strike ${lmp_strike:g}",
        annotation_position="top left",
    )
    if show_esa and esa_strike is not None:
        fig.add_hline(
            y=esa_strike,
            line_dash="dash",
            line_color=_ESA_COLOR,
            annotation_text=f"ESA Strike ${esa_strike:g}",
            annotation_position="top left",
        )
    if exposure is not None:
        fig.add_hline(
            y=exposure,
            line_dash="dash",
            line_color=_EXPOSURE_COLOR,
            annotation_text=f"Exposure ${exposure:.2f}",
            annotation_position="bottom left",
        )
    if show_lcoe and lcoe_strike is not None:
        fig.add_hline(
            y=lcoe_strike,
            line_dash="dash",
            line_color=_LCOE_COLOR,
            annotation_text=f"LCOE Strike ${lcoe_strike:g}",
            annotation_position="bottom left",
        )

    fig.update_layout(
        title=title,
        xaxis_title="Hour ending",
        yaxis_title="$/MWh",
        margin={"l": 10, "r": 10, "t": 40 if title else 20, "b": 10},
        height=420,
        showlegend=True,  # so the red "Dispatch hour" series is labeled
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.0, "x": 0},
        hovermode="x unified",
    )
    fig.update_xaxes(dtick=1)
    return fig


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
