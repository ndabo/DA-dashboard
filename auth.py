"""Simple shared-password gate for the internal DA Dashboard.

The password is read from Streamlit secrets (``APP_PASSWORD``) on Community
Cloud, or a local ``.env`` for development — never hard-coded. The check is
constant-time, and the entered password is discarded after verification.
"""
from __future__ import annotations

import hmac

import streamlit as st

import config


def password_matches(entered: str, actual: str | None) -> bool:
    """Constant-time compare. Fails closed when no password is configured."""
    if not actual:
        return False
    return hmac.compare_digest(str(entered), str(actual))


def require_password() -> None:
    """Block the app until the correct shared password is entered.

    Call once at the top of the app. Renders nothing (returns) once the
    session is authenticated.
    """
    if st.session_state.get("authenticated"):
        return

    actual = config.get_app_password()
    if not actual:
        # Fail closed: an internal tool must not deploy world-open by accident.
        st.error(
            "App password is not configured. Set APP_PASSWORD in the app's "
            "Streamlit secrets (or a local .env) to enable access.",
            icon=":material/lock:",
        )
        st.stop()

    def _check() -> None:
        if password_matches(st.session_state.get("password_input", ""), actual):
            st.session_state["authenticated"] = True
            del st.session_state["password_input"]  # don't keep it around
        else:
            st.session_state["authenticated"] = False

    st.title(":material/lock: DA Dashboard")
    st.caption("This is a private internal tool. Enter the access password to continue.")
    st.text_input(
        "Password",
        type="password",
        on_change=_check,
        key="password_input",
    )
    if st.session_state.get("authenticated") is False:
        st.error("Incorrect password.", icon=":material/error:")
    st.stop()
