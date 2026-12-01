"""Deadlock detection engine for ProtocolGuard.

Provides:
- ``DeadlockDetector``: Identifies reachable non-accepting terminal states in
  a ``ProductAutomaton`` using ``ReachabilityAnalyzer``, explains why no
  participant can proceed, and produces structured verification reports.
- ``find_deadlocks`` and ``is_deadlock_free``: Existing single-DFA helpers
  preserved for compatibility with existing verification modules.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .dfa import DFA
from .product_automata import GlobalState, ProductAutomaton
from .reachability import ReachabilityAnalyzer, find_path, reachable_states


class DeadlockError(ValueError):
    """Base exception for deadlock detection errors."""


class DeadlockDetector:
    """Deadlock detector for asynchronous ProductAutomaton systems."""

    def __init__(
        self,
        product_automaton: ProductAutomaton,
        reachability_analyzer: Optional[ReachabilityAnalyzer] = None,
    ) -> None:
        """Initialize a DeadlockDetector.

        Args:
            product_automaton: ProductAutomaton representing the composed system.
            reachability_analyzer: Optional pre-configured ReachabilityAnalyzer
                bound to ``product_automaton``. Created automatically if omitted.

        Raises:
            DeadlockError: If ``product_automaton`` or ``reachability_analyzer``
                is invalid or mismatched.
        """
        if not isinstance(product_automaton, ProductAutomaton):
            raise DeadlockError(
                "product_automaton must be an instance of ProductAutomaton."
            )

        if reachability_analyzer is None:
            analyzer = ReachabilityAnalyzer(product_automaton)
        else:
            if not isinstance(reachability_analyzer, ReachabilityAnalyzer):
                raise DeadlockError(
                    "reachability_analyzer must be an instance of "
                    "ReachabilityAnalyzer."
                )
            if reachability_analyzer.product_automaton is not product_automaton:
                raise DeadlockError(
                    "reachability_analyzer must belong to the same "
                    "ProductAutomaton instance."
                )
            analyzer = reachability_analyzer

        self.product_automaton: ProductAutomaton = product_automaton
        self.reachability_analyzer: ReachabilityAnalyzer = analyzer

    def is_deadlocked(self, global_state: GlobalState) -> bool:
        """Return True iff ``global_state`` is non-accepting with no enabled moves.

        Validates ``global_state`` via ``ProductAutomaton``. A valid accepting
        terminal state returns False.

        Args:
            global_state: Global state tuple ``(q_1, ..., q_n)``.

        Returns:
            True if ``global_state`` is non-accepting and has no outgoing
            transitions, otherwise False.

        Raises:
            InvalidGlobalStateError: If ``global_state`` is malformed or
                contains an unknown participant state.
        """
        if self.product_automaton.is_accepting(global_state):
            return False
        return not self.product_automaton.get_enabled_transitions(global_state)

    def detect_deadlocks(self) -> List[GlobalState]:
        """Detect all reachable deadlock states in the product automaton.

        Explores reachable global states via ``ReachabilityAnalyzer``, examines
        enabled transitions, and excludes valid accepting global states.

        Returns:
            List of reachable deadlock global state tuples.
        """
        transition_graph = self.reachability_analyzer.get_transition_graph()
        deadlocks: List[GlobalState] = []

        for state, enabled in transition_graph.items():
            if not enabled and not self.product_automaton.is_accepting(state):
                deadlocks.append(state)

        return deadlocks

    def explain_deadlock(self, global_state: GlobalState) -> Dict[str, Any]:
        """Produce a detailed explanation for why ``global_state`` is deadlocked.

        Args:
            global_state: Global state tuple ``(q_1, ..., q_n)``.

        Returns:
            Structured dictionary containing the global state, per-participant
            states and statuses, a human-readable reason why no participant can
            proceed, and the shortest counterexample trace (or None if the
            state is unreachable).

        Raises:
            InvalidGlobalStateError: If ``global_state`` is invalid.
            DeadlockError: If ``global_state`` is not deadlocked.
        """
        if self.product_automaton.is_accepting(global_state):
            raise DeadlockError(
                f"Global state {global_state!r} is an accepting state, "
                "not a deadlock."
            )

        enabled = self.product_automaton.get_enabled_transitions(global_state)
        if enabled:
            raise DeadlockError(
                f"Global state {global_state!r} is not deadlocked: "
                f"{len(enabled)} transition(s) are still enabled."
            )

        participants_info: List[Dict[str, Any]] = []
        blocked_labels: List[str] = []

        for idx, (automaton, local_state) in enumerate(
            zip(self.product_automaton.automata, global_state)
        ):
            is_local_accepting = local_state in automaton.accepting_states
            local_enabled = automaton.get_enabled_transitions(local_state)
            participant_label = automaton.name or f"Participant-{idx}"

            if is_local_accepting:
                status = (
                    "in accepting local state with no outgoing transitions"
                )
            else:
                status = (
                    "blocked in non-accepting local state with no outgoing "
                    "transitions"
                )
                blocked_labels.append(f"{participant_label}={local_state!r}")

            participants_info.append(
                {
                    "index": idx,
                    "name": automaton.name,
                    "state": local_state,
                    "is_accepting": is_local_accepting,
                    "enabled_transitions": local_enabled,
                    "status": status,
                }
            )

        reason = (
            f"Global state {global_state!r} is non-accepting and no participant "
            "has any enabled outgoing transitions; non-accepting participant(s) "
            f"cannot proceed: {', '.join(blocked_labels)}."
        )

        return {
            "global_state": global_state,
            "is_accepting": False,
            "participants": participants_info,
            "reason": reason,
            "trace": self.reachability_analyzer.get_shortest_path(global_state),
        }

    def get_deadlock_report(self) -> Dict[str, Any]:
        """Generate a complete deadlock verification report.

        Returns:
            Dictionary containing:
                - ``total_reachable_states``: Total reachable global states.
                - ``total_deadlock_states``: Number of detected deadlocks.
                - ``deadlock_states``: List of detected deadlock tuples.
                - ``deadlock_details``: List of explanations from
                  ``explain_deadlock()`` for each detected deadlock.
                - ``deadlock_free``: Boolean verification outcome.
                - ``status``: ``"DEADLOCK_FREE"`` or ``"DEADLOCK_DETECTED"``.
        """
        reachability_result = self.reachability_analyzer.analyze()
        deadlock_states = self.detect_deadlocks()
        deadlock_details = [
            self.explain_deadlock(state) for state in deadlock_states
        ]
        deadlock_free = len(deadlock_states) == 0

        return {
            "total_reachable_states": reachability_result["total_reachable_states"],
            "total_deadlock_states": len(deadlock_states),
            "deadlock_states": deadlock_states,
            "deadlock_details": deadlock_details,
            "deadlock_free": deadlock_free,
            "status": "DEADLOCK_FREE" if deadlock_free else "DEADLOCK_DETECTED",
        }


def find_deadlocks(dfa: DFA) -> List[Dict]:
    deadlocks = []
    for s in reachable_states(dfa):
        if s not in dfa.accepting and not dfa.enabled(s):
            deadlocks.append({"state": s, "trace": find_path(dfa, lambda x, s=s: x == s)})
    return deadlocks


def is_deadlock_free(dfa: DFA) -> bool:
    return not find_deadlocks(dfa)
