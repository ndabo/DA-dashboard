"""Tests for the shared-password gate (auth.py)."""
from __future__ import annotations

from streamlit.testing.v1 import AppTest

import config
from auth import password_matches

# Minimal app exercising just the gate, then some "protected" content.
GATE_SCRIPT = """
import auth
import streamlit as st
auth.require_password()
st.write("UNLOCKED-CONTENT")
"""


def _unlocked(at) -> bool:
    return any("UNLOCKED-CONTENT" in str(m.value) for m in at.markdown)


def test_matches_exact_password():
    assert password_matches("correct horse", "correct horse") is True


def test_rejects_wrong_password():
    assert password_matches("guess", "correct horse") is False


def test_rejects_when_no_password_configured():
    # If the app password isn't set, nobody gets in (fail closed).
    assert password_matches("anything", None) is False
    assert password_matches("anything", "") is False


def test_rejects_empty_entry_against_real_password():
    assert password_matches("", "correct horse") is False


def test_gate_blocks_before_password_entered():
    at = AppTest.from_string(GATE_SCRIPT)
    at.secrets["APP_PASSWORD"] = "s3cret"
    at.run()
    assert not _unlocked(at)          # protected content withheld
    assert len(at.text_input) == 1    # password prompt shown


def test_gate_rejects_wrong_password():
    at = AppTest.from_string(GATE_SCRIPT)
    at.secrets["APP_PASSWORD"] = "s3cret"
    at.run()
    at.text_input[0].set_value("nope").run()
    assert not _unlocked(at)
    assert any("Incorrect" in str(e.value) for e in at.error)


def test_gate_unlocks_with_correct_password():
    at = AppTest.from_string(GATE_SCRIPT)
    at.secrets["APP_PASSWORD"] = "s3cret"
    at.run()
    at.text_input[0].set_value("s3cret").run()
    assert _unlocked(at)


def test_gate_fails_closed_when_password_not_configured(monkeypatch):
    monkeypatch.setattr(config, "get_app_password", lambda: None)
    at = AppTest.from_string(GATE_SCRIPT)
    at.run()
    assert not _unlocked(at)
    assert any("not configured" in str(e.value) for e in at.error)
