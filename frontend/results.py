"""Verification results: reachability, deadlocks, invalid transitions, timeouts, retransmissions."""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from . import theme
from .state import arrow_path, fmt_ts, get_result, goto, is_stale, state_categories, CATEGORY_LABELS

HEADLINES = {"PASS": "Protocol verified", "WARNING": "Verified with warnings", "FAIL": "Verification failed"}


def render() -> None:
    theme.page_header("Verification results", "Detailed findings from the latest verification run.")
    result = get_result()
    if not result:
        theme.empty_state("No verification result yet.")
        st.button("Go to configuration", on_click=goto, args=("Configuration",))
        return

    if is_stale():
        st.warning("The configuration has changed since this result was generated.")
    for w in result.get("_warnings", []):
        st.info(w)
    status = result["status"]
    theme.status_banner(status, HEADLINES[status], result.get("status_reason", ""))

    s = result["summary"]
    cats = state_categories(result)
    tabs = st.tabs([
        "Reachability",
        f'Unreachable ({s["unreachable_states"]})',
        f'Deadlocks ({s["deadlocks"]})',
        f'Invalid transitions ({s["invalid_sequences"]})',
        f'Timeouts ({s["timeout_events"]})',
        f'Retransmissions ({s["retransmission_events"]})',
    ])

    reach = {r["state"]: r for r in result["reachability"]}
    states = {x["id"]: x for x in result["states"]}

    with tabs[0]:
        if not states:
            theme.empty_state("The backend returned no states.")
        else:
            show = st.radio("Show", ["All", "Reachable", "Unreachable"], horizontal=True, key="res_reach_filter")
            rows = []
            for sid, st_ in states.items():
                r = reach.get(sid, {})
                ok = r.get("reachable", True)
                if (show == "Reachable" and not ok) or (show == "Unreachable" and ok):
                    continue
                rows.append({"State": sid, "Category": CATEGORY_LABELS[cats[sid]],
                             "Reachable": "Yes" if ok else "No",
                             "Depth": r.get("depth") if r.get("depth") is not None else "-",
                             "Shortest path": arrow_path(r.get("shortest_path")),
                             "Description": st_.get("description", "")})
            theme.show_df(pd.DataFrame(rows))
            with st.expander(f'Transition table ({len(result["transitions"])})'):
                theme.show_df(pd.DataFrame(result["transitions"], columns=["source", "event", "target", "kind"])
                              .rename(columns=str.title))

    with tabs[1]:
        un = [sid for sid, r in reach.items() if not r["reachable"]]
        if not un:
            st.success("Every defined state is reachable from the initial state.")
        else:
            st.caption("These states exist in the automaton, but no sequence of events from the initial state leads to them.")
            theme.show_df(pd.DataFrame([{"State": sid, "Description": states.get(sid, {}).get("description", "")} for sid in un]))

    with tabs[2]:
        if not result["deadlocks"]:
            st.success("No deadlocks found. Every reachable state can make progress or is a final state.")
        for n, d in enumerate(result["deadlocks"]):
            with st.expander(f'{d["state"]}  \u00b7  {d["type"].replace("_", " ")}', expanded=(n == 0)):
                st.write(d["description"] or "No description supplied.")
                st.markdown("**Path from initial state**")
                theme.html_block(theme.path_chips(d["path"]))
                if d["involved"]:
                    st.markdown("**Participants involved**")
                    theme.html_block('<div class="pg-chips">' + "".join(
                        f'<span class="pg-chip">{theme.esc(p)}</span>' for p in d["involved"]) + "</div>")

    with tabs[3]:
        if not result["invalid_transitions"]:
            st.success("No invalid transitions reported.")
        else:
            st.caption("Events that the protocol does not permit in the given state. High severity means the event would break a protocol guarantee.")
            theme.show_df(pd.DataFrame([{
                "Severity": "High" if i["severity"] == "error" else "Low", "State": i["state"], "Event": i["event"],
                "Reason": i["reason"], "Sequence": " \u2192 ".join(i["sequence"]) if i["sequence"] else "-"}
                for i in result["invalid_transitions"]]))

    with tabs[4]:
        if not result["timeout_events"]:
            st.info("No timeout events occurred.")
        else:
            theme.show_df(pd.DataFrame([{
                "Time": fmt_ts(t["timestamp"]), "Sender": t["sender"], "Receiver": t["receiver"], "State": t["state"],
                "Attempt": t["attempt"], "Timeout (s)": t["timeout_seconds"]} for t in result["timeout_events"]]))

    with tabs[5]:
        if not result["retransmission_events"]:
            st.info("No retransmissions occurred.")
        else:
            theme.show_df(pd.DataFrame([{
                "Time": fmt_ts(r["timestamp"]), "Sender": r["sender"], "Receiver": r["receiver"],
                "Attempt": f'{r["attempt"]} / {r["max_attempts"]}', "Outcome": r["outcome"].title()}
                for r in result["retransmission_events"]]))

    st.divider()
    st.download_button("Download report (JSON)", data=json.dumps(result, indent=2, default=str),
                       file_name="protocolguard_report.json", mime="application/json")
