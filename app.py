"""ProtocolGuard - Communication Protocol Verification and Deadlock Detection.

Run with:  streamlit run app.py
"""
import traceback

import streamlit as st

st.set_page_config(page_title="ProtocolGuard", page_icon="\U0001F6E1\uFE0F", layout="wide",
                   initial_sidebar_state="expanded")

from frontend import configuration, dashboard, results, simulation, state, theme, visualization  # noqa: E402

PAGES = {
    "Dashboard": dashboard.render,
    "Configuration": configuration.render,
    "Verification Results": results.render,
    "State Graph": visualization.render,
    "Simulation": simulation.render,
}


def sidebar() -> str:
    with st.sidebar:
        theme.html_block('<div class="pg-brand"><div class="pg-logo">P</div><div>'
                         '<div class="pg-brand-name">ProtocolGuard</div>'
                         '<div class="pg-brand-sub">Formal protocol verification</div></div></div>')
        page = st.radio("Navigation", state.NAV_ITEMS, key="nav", label_visibility="collapsed")
        st.divider()
        result = state.get_result()
        if result:
            last = st.session_state.get("last_run")
            source = "Mock data" if result["source"] == "mock" else "Verification backend"
            theme.html_block(
                f'<div style="font-size:.85rem">{theme.status_pill(result["status"], "Status: " + result["status"])}'
                f'<div style="color:{theme.MUTED};margin-top:8px">Source: {theme.esc(source)}</div>'
                f'<div style="color:{theme.MUTED}">Last run: {last.strftime("%H:%M:%S") if last else "-"}</div></div>')
            if state.is_stale():
                st.caption("Configuration changed since the last run.")
        else:
            st.caption("No verification run yet.")
    return page


theme.inject_css()
state.init_session()
current = sidebar()
try:
    PAGES[current]()
except Exception as exc:  # keep the demo alive and show what went wrong
    st.error(f"This page failed to render: {exc}")
    with st.expander("Technical details"):
        st.code(traceback.format_exc())
