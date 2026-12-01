"""Reachability analysis engine for ProtocolGuard.

Provides:
- ``ReachabilityAnalyzer``: BFS-based reachability analysis, unreachable state
  identification, transition graph construction, and shortest-path queries
  for ``ProductAutomaton`` instances.
- ``reachable_states`` and ``find_path``: Existing single-DFA BFS helpers
  preserved for compatibility with existing verification modules.
"""
from __future__ import annotations

from collections import deque
import itertools
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Set, Tuple

from .dfa import DFA, State, Symbol
from .product_automata import GlobalState, ProductAutomaton, ProductTransition


class ReachabilityError(ValueError):
    """Base exception for reachability analysis errors."""


class ExploredTransition(NamedTuple):
    """Represents a discovered directed transition in the reachable graph."""

    source_state: GlobalState
    participant_index: int
    symbol: Symbol
    next_state: GlobalState


class ReachabilityAnalyzer:
    """Breadth-First Search (BFS) reachability analyzer for ProductAutomaton."""

    def __init__(self, product_automaton: ProductAutomaton) -> None:
        """Initialize the analyzer for a given ProductAutomaton.

        Args:
            product_automaton: Asynchronous product automaton to analyze.

        Raises:
            ReachabilityError: If ``product_automaton`` is invalid or empty.
        """
        if not isinstance(product_automaton, ProductAutomaton):
            raise ReachabilityError(
                "product_automaton must be an instance of ProductAutomaton."
            )
        if not product_automaton.automata:
            raise ReachabilityError(
                "product_automaton must contain at least one participant DFA."
            )

        self.product_automaton: ProductAutomaton = product_automaton
        self._reachable_states: Optional[Set[GlobalState]] = None
        self._unreachable_states: Optional[Set[GlobalState]] = None
        self._transition_graph: Optional[
            Dict[GlobalState, List[ProductTransition]]
        ] = None
        self._explored_transitions: Optional[List[ExploredTransition]] = None

    def _explore(self) -> None:
        """Run BFS from the initial global state and populate analysis caches."""
        initial = self.product_automaton.initial_state()
        visited: Set[GlobalState] = {initial}
        queue: deque[GlobalState] = deque([initial])
        transition_graph: Dict[GlobalState, List[ProductTransition]] = {}
        explored_transitions: List[ExploredTransition] = []

        while queue:
            current = queue.popleft()
            enabled = self.product_automaton.get_enabled_transitions(current)
            transition_graph[current] = list(enabled)

            for transition in enabled:
                explored_transitions.append(
                    ExploredTransition(
                        source_state=current,
                        participant_index=transition.participant_index,
                        symbol=transition.symbol,
                        next_state=transition.next_state,
                    )
                )
                if transition.next_state not in visited:
                    visited.add(transition.next_state)
                    queue.append(transition.next_state)

        all_possible_states = set(
            itertools.product(
                *(
                    automaton.states
                    for automaton in self.product_automaton.automata
                )
            )
        )
        self._reachable_states = visited
        self._unreachable_states = all_possible_states - visited
        self._transition_graph = transition_graph
        self._explored_transitions = explored_transitions

    def _ensure_explored(self) -> None:
        """Run BFS exploration lazily if results have not yet been computed."""
        if self._reachable_states is None:
            self._explore()

    def analyze(self) -> Dict[str, Any]:
        """Perform full BFS reachability analysis and return structured results.

        Returns:
            Dictionary containing:
                - ``initial_state``: Initial global state tuple.
                - ``reachable_states``: Set of reachable global state tuples.
                - ``unreachable_states``: Set of unreachable global state tuples.
                - ``explored_transitions``: List of ``ExploredTransition`` edges.
                - ``total_possible_states``: Cardinality of the Cartesian product.
                - ``total_reachable_states``: Number of reachable global states.
                - ``total_unreachable_states``: Number of unreachable global states.
        """
        self._explore()
        assert self._reachable_states is not None
        assert self._unreachable_states is not None
        assert self._explored_transitions is not None

        total_reachable = len(self._reachable_states)
        total_unreachable = len(self._unreachable_states)
        return {
            "initial_state": self.product_automaton.initial_state(),
            "reachable_states": set(self._reachable_states),
            "unreachable_states": set(self._unreachable_states),
            "explored_transitions": list(self._explored_transitions),
            "total_possible_states": total_reachable + total_unreachable,
            "total_reachable_states": total_reachable,
            "total_unreachable_states": total_unreachable,
        }

    def get_reachable_states(self) -> Set[GlobalState]:
        """Return all global states reachable from the initial state."""
        self._ensure_explored()
        assert self._reachable_states is not None
        return set(self._reachable_states)

    def get_unreachable_states(self) -> Set[GlobalState]:
        """Return all Cartesian-product global states not reachable from start."""
        self._ensure_explored()
        assert self._unreachable_states is not None
        return set(self._unreachable_states)

    def get_transition_graph(self) -> Dict[GlobalState, List[ProductTransition]]:
        """Return the explored reachable state-transition graph."""
        self._ensure_explored()
        assert self._transition_graph is not None
        return {
            state: list(transitions)
            for state, transitions in self._transition_graph.items()
        }

    def get_shortest_path(
        self, target_state: GlobalState
    ) -> Optional[List[ProductTransition]]:
        """Find the shortest transition sequence from initial state to target_state.

        Args:
            target_state: Valid global state tuple in the Cartesian product.

        Returns:
            Ordered list of ``ProductTransition`` steps from initial state to
            ``target_state`` (empty list if ``target_state`` is the initial
            state), or ``None`` if ``target_state`` is unreachable.

        Raises:
            InvalidGlobalStateError: If ``target_state`` is malformed or
                contains an unknown participant state.
        """
        # Delegate global state validation to ProductAutomaton.
        self.product_automaton.is_accepting(target_state)

        initial = self.product_automaton.initial_state()
        if target_state == initial:
            return []

        parent: Dict[GlobalState, Tuple[GlobalState, ProductTransition]] = {}
        visited: Set[GlobalState] = {initial}
        queue: deque[GlobalState] = deque([initial])

        while queue:
            current = queue.popleft()
            for step in self.product_automaton.get_enabled_transitions(current):
                next_state = step.next_state
                if next_state in visited:
                    continue
                visited.add(next_state)
                parent[next_state] = (current, step)
                if next_state == target_state:
                    path: List[ProductTransition] = []
                    cursor = target_state
                    while cursor != initial:
                        prev_state, transition = parent[cursor]
                        path.append(transition)
                        cursor = prev_state
                    path.reverse()
                    return path
                queue.append(next_state)

        return None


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
