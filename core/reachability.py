"""Reachability analysis via BFS."""
from __future__ import annotations
from collections import deque
from typing import Callable, List, Optional, Set

from .dfa import DFA, State


def reachable_states(dfa: DFA) -> Set[State]:
    seen = {dfa.start}
    queue = deque([dfa.start])
    while queue:
        s = queue.popleft()
        for sym in dfa.enabled(s):
            t = dfa.step(s, sym)
            if t not in seen:
                seen.add(t)
                queue.append(t)
    return seen


def find_path(dfa: DFA, target: Callable[[State], bool]) -> Optional[List[str]]:
    """Shortest sequence of symbols from start to a state satisfying `target`."""
    parent = {dfa.start: None}
    queue = deque([dfa.start])
    while queue:
        s = queue.popleft()
        if target(s):
            path: List[str] = []
            while parent[s] is not None:
                s, sym = parent[s]
                path.append(sym)
            return path[::-1]
        for sym in sorted(dfa.enabled(s)):
            t = dfa.step(s, sym)
            if t not in parent:
                parent[t] = (s, sym)
                queue.append(t)
    return None
