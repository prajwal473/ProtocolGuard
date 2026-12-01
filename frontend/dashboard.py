"""Dashboard: headline metrics, overall verdict and check summary."""
from __future__ import annotations

from typing import Any, Dict, List

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import streamlit as st  # noqa: E402

from . import theme  # noqa: E402
from .state import CATEGORY_LABELS, get_result, goto, is_stale, state_categories  # noqa: E402

CATEGORY_COLORS = {"initial": "#3B82F6", "intermediate": "#06B6D4", "final": "#22C55E",
                   "deadlock": "#EF4444", "unreachable": "#94A3B8"}


def _checks(result: Dict[str, Any]) -> List[Dict[str, str]]:
    s = result["summary"]
    errors = sum(1 for i in result["invalid_transitions"] if i["severity"] == "error")
    failed_retries = sum(1 for r in result["retransmission_events"] if r["outcome"] == "failed")
    return [
        {"name": "Reachability analysis", "status": "WARNING" if s["unreachable_states"] else "PASS",
         "detail": f'{s["reachable_states"]} of {s["total_states"]} states reachable'},
        {"name": "Deadlock freedom", "status": "FAIL" if s["deadlocks"] else "PASS",
         "detail": f'{s["deadlocks"]} deadlock state(s)' if s["deadlocks"] else "No dead ends or circular waits"},
        {"name": "Invalid sequence handling", "status": "WARNING" if errors else "PASS",
         "detail": f'{s["invalid_sequences"]} invalid sequence(s), {errors} high severity'},
        {"name": "Timeout & retransmission", "status": "WARNING" if failed_retries else "PASS",
         "detail": f'{s["timeout_events"]} timeout(s), {s["retransmission_events"]} retransmission(s)'
                   + (f", {failed_retries} unsuccessful" if failed_retries else "")},
    ]


def _composition_chart(result: Dict[str, Any]):
    cats = state_categories(result)
    counts = {k: sum(1 for c in cats.values() if c == k) for k in CATEGORY_COLORS}
    fig, ax = plt.subplots(figsize=(5.2, 2.6))
    theme.style_dark_axes(fig, ax)
    names = [CATEGORY_LABELS[k] for k in counts]
    bars = ax.barh(names, list(counts.values()), color=[CATEGORY_COLORS[k] for k in counts], height=0.6)
    ax.invert_yaxis()
    ax.set_xlim(0, max(max(counts.values(), default=1), 1) * 1.2)
    ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
    for bar, v in zip(bars, counts.values()):
        ax.text(bar.get_width() + 0.08, bar.get_y() + bar.get_height() / 2, str(v), va="center",
                color=theme.TEXT, fontsize=9)
    ax.grid(axis="x", color=theme.BORDER, linewidth=0.6)
    ax.set_axisbelow(True)
    fig.tight_layout()
    return fig


def render() -> None:
    result = get_result()
    if not result:
        theme.empty_state("No verification result yet.")
        st.button("Open configuration", on_click=goto, args=("Configuration",))
        return

    s, status = result["summary"], result["status"]
    source = "mock data" if result["source"] == "mock" else "verification backend"
    theme.html_block(
        '<div class="pg-hero"><div><div class="pg-title">ProtocolGuard</div>'
        '<div class="pg-sub">Communication protocol verification and deadlock detection. Multi-party protocols are '
        "modelled as DFAs, composed into a product automaton and checked by exhaustive state-space exploration.</div></div>"
        f'<div>{theme.status_pill(status, "Verification " + status)}</div></div>')

    if is_stale():
        st.warning("The configuration has changed since the last verification. Open Configuration and start verification to refresh.")
    for w in result.get("_warnings", []):
        st.info(w)

    headline = {"PASS": "Protocol verified", "WARNING": "Verified with warnings", "FAIL": "Verification failed"}[status]
    theme.status_banner(status, headline, result.get("status_reason") or f"Result from {source}.")

    theme.metric_cards([
        {"label": "Total states explored", "value": s["total_states"], "tone": "info",
         "caption": f'{s["total_transitions"]} transitions'},
        {"label": "Reachable states", "value": s["reachable_states"], "tone": "pass", "caption": "from the initial state"},
        {"label": "Unreachable states", "value": s["unreachable_states"], "tone": "warn" if s["unreachable_states"] else "muted",
         "caption": "defined but never entered"},
        {"label": "Deadlocks detected", "value": s["deadlocks"], "tone": "fail" if s["deadlocks"] else "pass",
         "caption": "dead ends and circular waits"},
        {"label": "Invalid sequences", "value": s["invalid_sequences"], "tone": "warn" if s["invalid_sequences"] else "pass",
         "caption": "rejected by the automaton"},
        {"label": "Overall status", "value": status, "tone": {"PASS": "pass", "WARNING": "warn", "FAIL": "fail"}[status],
         "caption": f'{s["duration_ms"]} ms' if s.get("duration_ms") is not None else "duration not reported"},
    ])

    left, right = st.columns([3, 2], gap="large")
    with left:
        rows = "".join(
            f'<tr><td>{theme.esc(c["name"])}</td><td>{theme.status_pill(c["status"])}</td>'
            f'<td class="detail">{theme.esc(c["detail"])}</td></tr>' for c in _checks(result))
        theme.html_block(f'<div class="pg-card"><h4>Verification checks</h4><table class="pg-checks">{rows}</table></div>')
        st.markdown("##### State space composition")
        if result["states"]:
            fig = _composition_chart(result)
            st.pyplot(fig)
            plt.close(fig)
        else:
            theme.empty_state("No states reported by the backend.")
    with right:
        cfg = result["config"]
        kv = [("Senders", cfg.get("num_senders")), ("Receivers", cfg.get("num_receivers")),
              ("Authentication", "Required" if cfg.get("require_auth") else "Off"),
              ("Acknowledgements", "Required" if cfg.get("require_ack") else "Off"),
              ("Timeout", f'{cfg.get("timeout_seconds")} s'), ("Max retransmissions", cfg.get("max_retransmissions"))]
        rows = "".join(f"<tr><td>{theme.esc(k)}</td><td>{theme.esc(v)}</td></tr>" for k, v in kv)
        theme.html_block(f'<div class="pg-card"><h4>Verified configuration</h4><table class="pg-kv">{rows}</table></div>')
        st.button("Change configuration", on_click=goto, args=("Configuration",), **theme.STRETCH)
        st.button("Open detailed results", on_click=goto, args=("Verification Results",), **theme.STRETCH)
