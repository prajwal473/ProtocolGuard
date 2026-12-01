"""Interactive protocol simulation: step through (or play) the backend's event trace."""
from __future__ import annotations

import time
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from . import theme
from .state import fmt_ts, get_result, goto, is_stale

STAGES = [
    ("auth_request", "Authentication request"),
    ("auth_success", "Authentication success"),
    ("message_sent", "Message sent"),
    ("ack_received", "Acknowledgement received"),
    ("timeout", "Timeout"),
    ("retransmission", "Retransmission"),
    ("completed", "Communication completed"),
]
EXTRA_STAGES = [("deadlock", "Deadlock")]
ROW_BG = {"success": "rgba(34,197,94,.14)", "warning": "rgba(245,158,11,.14)", "error": "rgba(239,68,68,.20)"}


# ---- callbacks (run before the next script run, so session_state writes are safe) ----
def _step(total: int) -> None:
    st.session_state["sim_idx"] = min(total, st.session_state.get("sim_idx", 0) + 1)


def _back() -> None:
    st.session_state["sim_idx"] = max(0, st.session_state.get("sim_idx", 0) - 1)


def _reset() -> None:
    st.session_state["sim_idx"] = 0


# ---- drawing ----
def _pipeline(events: List[Dict[str, Any]], idx: int) -> None:
    in_trace = {e["stage"] for e in events}
    shown = events[:idx]
    seen = {e["stage"] for e in shown}
    current = shown[-1] if shown else None
    stages = STAGES + [x for x in EXTRA_STAGES if x[0] in in_trace]
    cells = []
    for n, (key, label) in enumerate(stages, start=1):
        if current and current["stage"] == key:
            cls, tone = "active", theme.LEVEL_COLOR[current["level"]]
        elif key in seen:
            cls, tone = "done", theme.PASS
        elif key not in in_trace:
            cls, tone = "skipped", theme.BORDER
        else:
            cls, tone = "", theme.BORDER
        note = " (not in this run)" if cls == "skipped" else ""
        cells.append(f'<div class="pg-step {cls}" style="--tone:{tone}"><div class="n">Stage {n}</div>'
                     f'{theme.esc(label)}{note}</div>')
    theme.html_block(f'<div class="pg-steps">{"".join(cells)}</div>')


def _current_event(events: List[Dict[str, Any]], idx: int) -> None:
    if idx == 0:
        theme.html_block('<div class="pg-event" style="--tone:#243461"><div class="title">Ready</div>'
                         '<div class="meta">Press Step or Play to start the simulation.</div></div>')
        return
    e = events[idx - 1]
    color = theme.LEVEL_COLOR[e["level"]]
    theme.html_block(
        f'<div class="pg-event" style="--tone:{color}"><div class="title">Step {idx}: {theme.esc(e["event"])}</div>'
        f'<div class="meta">{theme.esc(fmt_ts(e["timestamp"]))} &nbsp;\u00b7&nbsp; {theme.esc(e["sender"])} '
        f'&rarr; {theme.esc(e["receiver"])} &nbsp;\u00b7&nbsp; {theme.esc(e["from_state"])} &rarr; {theme.esc(e["to_state"])}</div>'
        f'<div class="meta">{theme.esc(e["detail"])}</div></div>')


def _log(events: List[Dict[str, Any]], idx: int) -> None:
    st.markdown("##### Event log")
    if idx == 0:
        st.caption("No events yet.")
        return
    df = pd.DataFrame([{
        "Step": e["step"], "Time": fmt_ts(e["timestamp"]), "Sender": e["sender"], "Receiver": e["receiver"],
        "Event": e["event"], "Transition": f'{e["from_state"]} \u2192 {e["to_state"]}', "Detail": e["detail"],
        "_level": e["level"]} for e in events[:idx]])

    def tint(row):
        return [f"background-color: {ROW_BG.get(row['_level'], 'transparent')}"] * len(row)

    try:
        theme.show_df(df.style.apply(tint, axis=1).hide(axis="columns", subset=["_level"]))
    except Exception:  # very old pandas/streamlit: fall back to a plain table
        theme.show_df(df.drop(columns=["_level"]))


def _view(events: List[Dict[str, Any]], idx: int) -> None:
    st.progress(idx / len(events), text=f"{idx} of {len(events)} events")
    _pipeline(events, idx)
    _current_event(events, idx)
    _log(events, idx)


def render() -> None:
    theme.page_header("Protocol simulation",
                      "Replay the event trace step by step: authentication, transmission, acknowledgement, timeout and retransmission.")
    result = get_result()
    events = result["simulation_trace"] if result else []
    if not events:
        theme.empty_state("This result has no simulation trace. Run verification, or have the backend return 'simulation_trace'.")
        st.button("Go to configuration", on_click=goto, args=("Configuration",))
        return
    if is_stale():
        st.warning("The configuration has changed since this trace was generated. Re-run verification to refresh it.")

    total = len(events)
    idx = max(0, min(total, st.session_state.get("sim_idx", 0)))
    st.session_state["sim_idx"] = idx

    c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1, 2])
    c1.button("Reset", on_click=_reset, **theme.STRETCH)
    c2.button("Back", on_click=_back, disabled=idx == 0, **theme.STRETCH)
    c3.button("Step", on_click=_step, args=(total,), disabled=idx >= total, type="primary", **theme.STRETCH)
    play = c4.button("Play all", **theme.STRETCH)
    delay = c5.slider("Seconds per event", 0.2, 2.0, 0.7, 0.1)

    view = st.empty()
    with view.container():
        _view(events, idx)

    if play:
        start = 0 if idx >= total else idx
        for i in range(start + 1, total + 1):
            st.session_state["sim_idx"] = i
            with view.container():
                _view(events, i)
            if i < total:
                time.sleep(delay)
        st.rerun()  # refresh button enabled/disabled states after playback
