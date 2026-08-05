"""Smoke tests: both tabs render and the app is gated + tabbed.

Hermetic: we pre-seed the Source radio to "CSV export" (via its session_state
key) so no live PJM fetch happens during the test.
"""
from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _run():
    at = AppTest.from_file(APP_PATH)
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


def test_optimizer_tab_shows_its_inputs():
    # The optimizer input widgets render before the data load, so this is
    # hermetic (no data needed). Proves render_optimizer's body executed.
    at = _run()
    labels = [n.label for n in at.number_input]
    assert "Fuel cap (MWh/day)" in labels
    assert "Min run (h)" in labels
    assert not at.exception


def test_optimizer_tab_has_a_run_button():
    at = _run()
    assert any("Run optimizer" in (b.label or "") for b in at.button)


def test_optimizer_does_not_compute_until_run_clicked():
    # Before clicking Run, no optimizer metric cards are rendered.
    at = _run()
    labels = [m.label for m in at.metric]
    assert "Net Profit" not in labels
