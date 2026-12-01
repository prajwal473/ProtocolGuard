"""Deadlock detection: reachable, non-accepting states with no outgoing moves."""
from __future__ import annotations
from typing import Dict, List

from .dfa import DFA
from .reachability import find_path, reachable_states


def find_deadlocks(dfa: DFA) -> List[Dict]:
    deadlocks = []
    for s in reachable_states(dfa):
        if s not in dfa.accepting and not dfa.enabled(s):
            deadlocks.append({"state": s, "trace": find_path(dfa, lambda x, s=s: x == s)})
    return deadlocks


def is_deadlock_free(dfa: DFA) -> bool:
    return not find_deadlocks(dfa)
