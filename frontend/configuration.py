"""Protocol configuration page and the 'Start verification' action."""
from __future__ import annotations

from typing import Dict

import streamlit as st

from . import theme
from .backend_adapter import DEFAULT_CONFIG
from .state import get_config, get_result, goto, is_stale, run_and_store

PRESETS: Dict[str, Dict[str, object]] = {
    "Baseline (1 \u00d7 1)": {"num_senders": 1, "num_receivers": 1, "require_auth": True, "require_ack": True,
                             "timeout_seconds": 5.0, "max_retransmissions": 1},
    "Contention (2 \u00d7 2)": {"num_senders": 2, "num_receivers": 2, "require_auth": True, "require_ack": True,
                              "timeout_seconds": 5.0, "max_retransmissions": 2},
    "No retransmission": {"num_senders": 1, "num_receivers": 1, "require_auth": True, "require_ack": True,
                          "timeout_seconds": 5.0, "max_retransmissions": 0},
    "Defaults": dict(DEFAULT_CONFIG),
}


def _apply_preset(name: str) -> None:
    """Button callback: writes widget state before the widgets are created on the next run."""
    for key, value in PRESETS[name].items():
        st.session_state[f"w_{key}"] = value


def _hints(cfg: Dict[str, object]) -> list:
    hints = []
    if cfg["require_ack"] and cfg["max_retransmissions"] == 0:
        hints.append("Acknowledgements are required but retransmission is disabled: a lost ACK leaves the sender with no recovery path.")
    if not cfg["require_ack"]:
        hints.append("Without acknowledgements the sender cannot detect loss, so timeout and retransmission settings are unused.")
    if cfg["require_ack"] and cfg["timeout_seconds"] < 2:
        hints.append("A short timeout can fire before a slow ACK arrives and cause spurious retransmissions.")
    if cfg["require_auth"] and cfg["num_senders"] > 1 and cfg["num_receivers"] > 1:
        hints.append("Several senders competing for several receivers increases the chance of circular waits.")
    return hints


def render() -> None:
    theme.page_header("Protocol configuration",
                      "Define the protocol to verify. Changes apply when you start verification.")
    config = get_config()
    for key, value in config.items():
        st.session_state.setdefault(f"w_{key}", value)

    st.markdown("**Quick presets**")
    cols = st.columns(len(PRESETS))
    for col, name in zip(cols, PRESETS):
        col.button(name, key=f"preset_{name}", on_click=_apply_preset, args=(name,), **theme.STRETCH)

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.markdown("##### Topology")
        a, b = st.columns(2)
        a.number_input("Number of senders", min_value=1, max_value=8, step=1, key="w_num_senders")
        b.number_input("Number of receivers", min_value=1, max_value=8, step=1, key="w_num_receivers")
        st.markdown("##### Security and reliability")
        c, d = st.columns(2)
        c.toggle("Authentication required", key="w_require_auth",
                 help="Peers must complete an authentication handshake before any message is sent.")
        d.toggle("Acknowledgement required", key="w_require_ack",
                 help="Every message must be acknowledged by the receiver.")
        st.markdown("##### Timing")
        ack_on = bool(st.session_state["w_require_ack"])
        st.slider("Timeout duration (seconds)", min_value=0.5, max_value=30.0, step=0.5,
                  key="w_timeout_seconds", disabled=not ack_on)
        st.slider("Maximum retransmission attempts", min_value=0, max_value=10, step=1,
                  key="w_max_retransmissions", disabled=not ack_on)
        if not ack_on:
            st.caption("Timing options apply only when acknowledgements are required.")

    # Persist widget values into the shared config (the single source of truth)
    config.update({
        "num_senders": int(st.session_state["w_num_senders"]),
        "num_receivers": int(st.session_state["w_num_receivers"]),
        "require_auth": bool(st.session_state["w_require_auth"]),
        "require_ack": bool(st.session_state["w_require_ack"]),
        "timeout_seconds": float(st.session_state["w_timeout_seconds"]),
        "max_retransmissions": int(st.session_state["w_max_retransmissions"]),
    })

    with right:
        kv = [("Senders \u00d7 receivers", f'{config["num_senders"]} \u00d7 {config["num_receivers"]}'),
              ("Channels", config["num_senders"] * config["num_receivers"]),
              ("Authentication", "Required" if config["require_auth"] else "Off"),
              ("Acknowledgements", "Required" if config["require_ack"] else "Off"),
              ("Timeout", f'{config["timeout_seconds"]:g} s' if config["require_ack"] else "n/a"),
              ("Max retransmissions", config["max_retransmissions"] if config["require_ack"] else "n/a")]
        rows = "".join(f"<tr><td>{theme.esc(k)}</td><td>{theme.esc(v)}</td></tr>" for k, v in kv)
        theme.html_block(f'<div class="pg-card"><h4>Current configuration</h4><table class="pg-kv">{rows}</table></div>')
        for hint in _hints(config):
            st.info(hint)

    st.divider()
    if st.button("Start verification", type="primary", key="run_verification", **theme.STRETCH):
        with st.spinner("Running verification..."):
            result = run_and_store(config)
        st.success(f'Verification finished: {result["status"]} '
                   f'({result["summary"]["total_states"]} states, {result["summary"]["deadlocks"]} deadlocks).')
        for w in result.get("_warnings", []):
            st.warning(w)

    result = get_result()
    if result:
        if is_stale():
            st.warning("The configuration has changed since the last verification. The results below are out of date.")
        theme.html_block(
            f'<div class="pg-card"><h4>Latest verification</h4>{theme.status_pill(result["status"])} '
            f'<span style="color:{theme.MUTED}">&nbsp;{theme.esc(result.get("status_reason", ""))}</span></div>')
        x, y, z = st.columns(3)
        x.button("View results", on_click=goto, args=("Verification Results",), **theme.STRETCH)
        y.button("View state graph", on_click=goto, args=("State Graph",), **theme.STRETCH)
        z.button("Run simulation", on_click=goto, args=("Simulation",), **theme.STRETCH)
