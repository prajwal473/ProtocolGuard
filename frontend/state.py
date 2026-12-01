"""Session-state helpers and small derived-data utilities shared by all pages."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

import streamlit as st

from .backend_adapter import DEFAULT_CONFIG, run_verification

NAV_ITEMS = ["Dashboard", "Configuration", "Verification Results", "State Graph", "Simulation"]

CATEGORY_LABELS = {
    "initial": "Initial", "intermediate": "Intermediate", "final": "Final",
    "deadlock": "Deadlock", "unreachable": "Unreachable",
}


def init_session() -> None:
    ss = st.session_state
    ss.setdefault("config", dict(DEFAULT_CONFIG))
    ss.setdefault("nav", NAV_ITEMS[0])
    ss.setdefault("sim_idx", 0)
    if "result" not in ss:
        run_and_store(ss["config"])


def get_config() -> Dict[str, Any]:
    return st.session_state["config"]


def get_result() -> Optional[Dict[str, Any]]:
    return st.session_state.get("result")


def run_and_store(config: Dict[str, Any]) -> Dict[str, Any]:
    """Run verification through the backend adapter and publish it to every page."""
    result = run_verification(dict(config))
    ss = st.session_state
    ss["result"] = result
    ss["result_config"] = dict(config)
    ss["last_run"] = datetime.now()
    ss["sim_idx"] = 0  # a new result invalidates simulation progress
    return result


def is_stale() -> bool:
    """True when the configuration differs from what the current result was built with."""
    ss = st.session_state
    return ss.get("result_config") != ss.get("config")


def goto(page: str) -> None:
    """Use as a button ``on_click`` callback to switch page."""
    st.session_state["nav"] = page


def fmt_ts(iso: str) -> str:
    try:
        return datetime.fromisoformat(str(iso)).strftime("%H:%M:%S.%f")[:-3]
    except (ValueError, TypeError):
        return str(iso) if iso else "-"


def arrow_path(path: Optional[List[str]]) -> str:
    return " \u2192 ".join(path) if path else "-"


def state_categories(result: Dict[str, Any]) -> Dict[str, str]:
    """Map state id -> initial | intermediate | final | deadlock | unreachable."""
    reach = {r["state"]: r for r in result.get("reachability", [])}
    dead = {d["state"] for d in result.get("deadlocks", [])}
    cats: Dict[str, str] = {}
    for s in result.get("states", []):
        sid = s["id"]
        if not reach.get(sid, {}).get("reachable", True):
            cats[sid] = "unreachable"
        elif s.get("type") == "deadlock" or sid in dead:
            cats[sid] = "deadlock"
        elif s.get("type") in ("initial", "final"):
            cats[sid] = s["type"]
        else:
            cats[sid] = "intermediate"
    return cats
