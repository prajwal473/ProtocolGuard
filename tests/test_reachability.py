"""Unit tests for the BFS ReachabilityAnalyzer engine."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.dfa import DFA
from core.product_automata import (
    InvalidGlobalStateError,
    ProductAutomaton,
    ProductTransition,
)
from core.reachability import (
    ExploredTransition,
    ReachabilityAnalyzer,
    ReachabilityError,
)


def make_partial_protocol() -> ProductAutomaton:
    """Two DFAs where one state in DFA A is completely unreachable."""
    a = DFA(
        states={"a0", "a1", "a_dead"},
        alphabet={"x", "y"},
        transitions={("a0", "x"): "a1"},
        initial_state="a0",
        accepting_states={"a1"},
        name="A",
    )
    b = DFA(
        states={"b0", "b1"},
        alphabet={"u"},
        transitions={("b0", "u"): "b1"},
        initial_state="b0",
        accepting_states={"b1"},
        name="B",
    )
    return ProductAutomaton([a, b], name="PartialProtocol")


def make_cyclic_protocol() -> ProductAutomaton:
    """Two DFAs with self-loops and multi-state cycles."""
    a = DFA(
        states={"a0", "a1"},
        alphabet={"go", "back", "tick"},
        transitions={
            ("a0", "go"): "a1",
            ("a1", "back"): "a0",
            ("a0", "tick"): "a0",
        },
        initial_state="a0",
        accepting_states={"a1"},
        name="CyclicA",
    )
    b = DFA(
        states={"b0", "b1"},
        alphabet={"step"},
        transitions={
            ("b0", "step"): "b1",
            ("b1", "step"): "b0",
        },
        initial_state="b0",
        accepting_states={"b1"},
        name="CyclicB",
    )
    return ProductAutomaton([a, b], name="CyclicProtocol")


# 1. Initial state is reachable
def test_initial_state_is_reachable() -> None:
    pa = make_partial_protocol()
    analyzer = ReachabilityAnalyzer(pa)
    result = analyzer.analyze()

    assert result["initial_state"] == ("a0", "b0")
    assert ("a0", "b0") in result["reachable_states"]
    assert ("a0", "b0") in analyzer.get_reachable_states()


# 2. All reachable states are discovered
def test_all_reachable_states_discovered() -> None:
    pa = make_partial_protocol()
    analyzer = ReachabilityAnalyzer(pa)

    expected_reachable = {
        ("a0", "b0"),
        ("a1", "b0"),
        ("a0", "b1"),
        ("a1", "b1"),
    }
    assert analyzer.get_reachable_states() == expected_reachable


# 3. Unreachable states are identified
def test_unreachable_states_identified() -> None:
    pa = make_partial_protocol()
    analyzer = ReachabilityAnalyzer(pa)

    expected_unreachable = {
        ("a_dead", "b0"),
        ("a_dead", "b1"),
    }
    assert analyzer.get_unreachable_states() == expected_unreachable
    assert analyzer.get_reachable_states().isdisjoint(
        analyzer.get_unreachable_states()
    )


# 4. Cycles do not cause infinite loops
def test_cycles_do_not_cause_infinite_loops() -> None:
    pa = make_cyclic_protocol()
    analyzer = ReachabilityAnalyzer(pa)
    result = analyzer.analyze()

    assert result["reachable_states"] == {
        ("a0", "b0"),
        ("a1", "b0"),
        ("a0", "b1"),
        ("a1", "b1"),
    }
    assert result["unreachable_states"] == set()
    graph = analyzer.get_transition_graph()
    assert len(graph) == 4
    assert len(result["explored_transitions"]) > 0
    assert all(isinstance(edge, ExploredTransition) for edge in result["explored_transitions"])


# 5. Duplicate states are not explored repeatedly
def test_duplicate_states_not_explored_repeatedly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pa = make_cyclic_protocol()
    visited_expansion_calls: list[tuple] = []
    original_get_enabled = pa.get_enabled_transitions

    def tracked_get_enabled(global_state: tuple) -> list[ProductTransition]:
        visited_expansion_calls.append(global_state)
        return original_get_enabled(global_state)

    monkeypatch.setattr(pa, "get_enabled_transitions", tracked_get_enabled)

    analyzer = ReachabilityAnalyzer(pa)
    analyzer.analyze()

    # Each of the 4 reachable states must be expanded strictly once
    assert len(visited_expansion_calls) == 4
    assert len(set(visited_expansion_calls)) == 4


# 6, 7, 8. Total, reachable, and unreachable state counts
def test_state_counts() -> None:
    pa = make_partial_protocol()
    analyzer = ReachabilityAnalyzer(pa)
    result = analyzer.analyze()

    # |Q_A| = 3, |Q_B| = 2 -> total possible = 6
    assert result["total_possible_states"] == 6
    assert result["total_reachable_states"] == 4
    assert result["total_unreachable_states"] == 2
    assert (
        result["total_possible_states"]
        == result["total_reachable_states"] + result["total_unreachable_states"]
    )


# 9. Shortest path to reachable state
def test_shortest_path_to_reachable_state() -> None:
    # A has both a 1-step shortcut ("fast") and a 2-step path ("s1", "s2") to "done"
    a = DFA(
        states={"start", "mid", "done"},
        alphabet={"fast", "s1", "s2"},
        transitions={
            ("start", "fast"): "done",
            ("start", "s1"): "mid",
            ("mid", "s2"): "done",
        },
        initial_state="start",
        accepting_states={"done"},
        name="ShortcutA",
    )
    b = DFA(
        states={"b0", "b1"},
        alphabet={"step"},
        transitions={("b0", "step"): "b1"},
        initial_state="b0",
        accepting_states={"b1"},
        name="B",
    )
    pa = ProductAutomaton([a, b])
    analyzer = ReachabilityAnalyzer(pa)

    # Shortest path to initial state is empty
    assert analyzer.get_shortest_path(("start", "b0")) == []

    # Shortest path to ("done", "b1") takes 2 steps ("fast" + "step"), not 3
    path = analyzer.get_shortest_path(("done", "b1"))
    assert path is not None
    assert len(path) == 2

    # Replaying the path on ProductAutomaton reaches the exact target state
    state = pa.initial_state()
    for step in path:
        state = pa.transition(state, step.participant_index, step.symbol)
    assert state == ("done", "b1")


# 10. Unreachable target returns None
def test_unreachable_target_returns_none() -> None:
    pa = make_partial_protocol()
    analyzer = ReachabilityAnalyzer(pa)

    assert analyzer.get_shortest_path(("a_dead", "b0")) is None
    assert analyzer.get_shortest_path(("a_dead", "b1")) is None


# 11. Four-participant product automaton
def test_four_participant_product_automaton() -> None:
    def make_toggle(name: str, reachable: bool = True) -> DFA:
        transitions = {("0", "on"): "1"} if reachable else {}
        return DFA(
            states={"0", "1"},
            alphabet={"on"},
            transitions=transitions,
            initial_state="0",
            accepting_states={"1"},
            name=name,
        )

    pa = ProductAutomaton(
        [
            make_toggle("P0", reachable=True),
            make_toggle("P1", reachable=True),
            make_toggle("P2", reachable=True),
            make_toggle("P3", reachable=False),
        ],
        name="FourParticipants",
    )
    analyzer = ReachabilityAnalyzer(pa)
    result = analyzer.analyze()

    # 2^4 = 16 total states; P3 cannot leave "0", so 2^3 = 8 reachable, 8 unreachable
    assert result["total_possible_states"] == 16
    assert result["total_reachable_states"] == 8
    assert result["total_unreachable_states"] == 8

    path = analyzer.get_shortest_path(("1", "1", "1", "0"))
    assert path is not None
    assert len(path) == 3
    assert analyzer.get_shortest_path(("1", "1", "1", "1")) is None


# 12. Empty or invalid input handling
def test_empty_or_invalid_input_handling() -> None:
    with pytest.raises(ReachabilityError):
        ReachabilityAnalyzer(None)  # type: ignore[arg-type]
    with pytest.raises(ReachabilityError):
        ReachabilityAnalyzer("not_a_product_automaton")  # type: ignore[arg-type]

    pa = make_partial_protocol()
    analyzer = ReachabilityAnalyzer(pa)

    with pytest.raises(InvalidGlobalStateError):
        analyzer.get_shortest_path(["a0", "b0"])  # type: ignore[arg-type]
    with pytest.raises(InvalidGlobalStateError):
        analyzer.get_shortest_path(("a0",))
    with pytest.raises(InvalidGlobalStateError):
        analyzer.get_shortest_path(("nonexistent", "b0"))


def test_returned_collections_are_isolated_copies() -> None:
    pa = make_partial_protocol()
    analyzer = ReachabilityAnalyzer(pa)

    reachable = analyzer.get_reachable_states()
    reachable.clear()
    assert len(analyzer.get_reachable_states()) == 4

    graph = analyzer.get_transition_graph()
    graph[("a0", "b0")].clear()
    assert len(analyzer.get_transition_graph()[("a0", "b0")]) == 2
