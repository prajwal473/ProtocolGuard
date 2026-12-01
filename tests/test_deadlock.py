"""Unit tests for the DeadlockDetector engine."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.deadlock import DeadlockDetector, DeadlockError
from core.dfa import DFA
from core.product_automata import InvalidGlobalStateError, ProductAutomaton
from core.reachability import ReachabilityAnalyzer


def make_deadlock_free_system() -> ProductAutomaton:
    """Two participants that reach a single valid accepting terminal state."""
    client = DFA(
        states={"c0", "c1"},
        alphabet={"req"},
        transitions={("c0", "req"): "c1"},
        initial_state="c0",
        accepting_states={"c1"},
        name="Client",
    )
    server = DFA(
        states={"s0", "s1"},
        alphabet={"ack"},
        transitions={("s0", "ack"): "s1"},
        initial_state="s0",
        accepting_states={"s1"},
        name="Server",
    )
    return ProductAutomaton([client, server], name="CleanHandshake")


def make_single_deadlock_system() -> ProductAutomaton:
    """Client finishes in accepting state, Server gets stuck in non-accepting state."""
    client = DFA(
        states={"c0", "c1"},
        alphabet={"req"},
        transitions={("c0", "req"): "c1"},
        initial_state="c0",
        accepting_states={"c1"},
        name="Client",
    )
    server = DFA(
        states={"s0", "s1", "s2"},
        alphabet={"recv", "ack"},
        # Missing ("s1", "ack") -> "s2" causes server to stall at s1
        transitions={("s0", "recv"): "s1"},
        initial_state="s0",
        accepting_states={"s2"},
        name="Server",
    )
    return ProductAutomaton([client, server], name="BrokenServer")


# 1. Deadlock-free automaton
def test_deadlock_free_automaton() -> None:
    pa = make_deadlock_free_system()
    detector = DeadlockDetector(pa)

    assert detector.detect_deadlocks() == []
    report = detector.get_deadlock_report()
    assert report["deadlock_free"] is True
    assert report["status"] == "DEADLOCK_FREE"
    assert report["total_deadlock_states"] == 0


# 2. Single deadlock state
def test_single_deadlock_state() -> None:
    pa = make_single_deadlock_system()
    detector = DeadlockDetector(pa)

    deadlocks = detector.detect_deadlocks()
    assert deadlocks == [("c1", "s1")]
    assert detector.is_deadlocked(("c1", "s1")) is True


# 3. Multiple deadlock states
def test_multiple_deadlock_states() -> None:
    p1 = DFA(
        states={"a0", "a_err1", "a_err2"},
        alphabet={"branch1", "branch2"},
        transitions={
            ("a0", "branch1"): "a_err1",
            ("a0", "branch2"): "a_err2",
        },
        initial_state="a0",
        accepting_states=set(),
        name="BranchingA",
    )
    p2 = DFA(
        states={"b0", "b1"},
        alphabet={"done"},
        transitions={("b0", "done"): "b1"},
        initial_state="b0",
        accepting_states={"b1"},
        name="WorkerB",
    )
    pa = ProductAutomaton([p1, p2], name="MultiDeadlock")
    detector = DeadlockDetector(pa)

    deadlocks = set(detector.detect_deadlocks())
    assert deadlocks == {("a_err1", "b1"), ("a_err2", "b1")}
    assert len(deadlocks) == 2


# 4. Valid accepting terminal state
def test_valid_accepting_terminal_state_not_deadlocked() -> None:
    pa = make_deadlock_free_system()
    detector = DeadlockDetector(pa)

    # ("c1", "s1") has no outgoing transitions, but both participants are accepting
    assert pa.get_enabled_transitions(("c1", "s1")) == []
    assert pa.is_accepting(("c1", "s1")) is True
    assert detector.is_deadlocked(("c1", "s1")) is False
    assert ("c1", "s1") not in detector.detect_deadlocks()


# 5. Non-accepting terminal state
def test_non_accepting_terminal_state_is_deadlocked() -> None:
    p = DFA(
        states={"q0", "q1"},
        alphabet={"fail"},
        transitions={("q0", "fail"): "q1"},
        initial_state="q0",
        accepting_states=set(),
        name="SingleStall",
    )
    pa = ProductAutomaton([p])
    detector = DeadlockDetector(pa)

    assert pa.get_enabled_transitions(("q1",)) == []
    assert pa.is_accepting(("q1",)) is False
    assert detector.is_deadlocked(("q1",)) is True
    assert detector.detect_deadlocks() == [("q1",)]


# 6. Deadlock involving multiple participants
def test_deadlock_involving_multiple_participants() -> None:
    p1 = DFA(
        states={"p1_0", "p1_wait"},
        alphabet={"m1"},
        transitions={("p1_0", "m1"): "p1_wait"},
        initial_state="p1_0",
        accepting_states=set(),
        name="Node1",
    )
    p2 = DFA(
        states={"p2_0", "p2_wait"},
        alphabet={"m2"},
        transitions={("p2_0", "m2"): "p2_wait"},
        initial_state="p2_0",
        accepting_states=set(),
        name="Node2",
    )
    p3 = DFA(
        states={"p3_0", "p3_done"},
        alphabet={"m3"},
        transitions={("p3_0", "m3"): "p3_done"},
        initial_state="p3_0",
        accepting_states={"p3_done"},
        name="Node3",
    )
    pa = ProductAutomaton([p1, p2, p3], name="ThreeNodes")
    detector = DeadlockDetector(pa)

    deadlocks = detector.detect_deadlocks()
    assert deadlocks == [("p1_wait", "p2_wait", "p3_done")]

    explanation = detector.explain_deadlock(("p1_wait", "p2_wait", "p3_done"))
    assert "Node1='p1_wait'" in explanation["reason"]
    assert "Node2='p2_wait'" in explanation["reason"]
    assert "Node3" not in explanation["reason"]


# 7. Unreachable terminal state
def test_unreachable_terminal_state_excluded_from_detection() -> None:
    p1 = DFA(
        states={"a0", "a1", "a_unreachable_dead"},
        alphabet={"go"},
        transitions={("a0", "go"): "a1"},
        initial_state="a0",
        accepting_states={"a1"},
        name="P1",
    )
    p2 = DFA(
        states={"b0", "b1"},
        alphabet={"run"},
        transitions={("b0", "run"): "b1"},
        initial_state="b0",
        accepting_states={"b1"},
        name="P2",
    )
    pa = ProductAutomaton([p1, p2])
    detector = DeadlockDetector(pa)

    # Structurally ("a_unreachable_dead", "b1") is terminal & non-accepting,
    # but it is unreachable so detect_deadlocks() must NOT report it.
    assert detector.is_deadlocked(("a_unreachable_dead", "b1")) is True
    assert detector.detect_deadlocks() == []
    assert detector.get_deadlock_report()["deadlock_free"] is True


# 8. Deadlock explanation
def test_deadlock_explanation() -> None:
    pa = make_single_deadlock_system()
    detector = DeadlockDetector(pa)

    explanation = detector.explain_deadlock(("c1", "s1"))
    assert explanation["global_state"] == ("c1", "s1")
    assert explanation["is_accepting"] is False
    assert len(explanation["participants"]) == 2
    assert explanation["participants"][0]["name"] == "Client"
    assert explanation["participants"][0]["state"] == "c1"
    assert explanation["participants"][0]["is_accepting"] is True
    assert explanation["participants"][1]["name"] == "Server"
    assert explanation["participants"][1]["state"] == "s1"
    assert explanation["participants"][1]["is_accepting"] is False
    assert "Server='s1'" in explanation["reason"]
    assert len(explanation["trace"]) == 2

    # Non-deadlocked states cannot be explained as deadlocks
    with pytest.raises(DeadlockError):
        detector.explain_deadlock(("c0", "s0"))


# 9. Invalid global state and invalid constructor inputs
def test_invalid_global_state_and_invalid_inputs() -> None:
    pa = make_single_deadlock_system()
    detector = DeadlockDetector(pa)

    with pytest.raises(InvalidGlobalStateError):
        detector.is_deadlocked(["c1", "s1"])  # type: ignore[arg-type]
    with pytest.raises(InvalidGlobalStateError):
        detector.is_deadlocked(("c1",))
    with pytest.raises(InvalidGlobalStateError):
        detector.is_deadlocked(("c1", "unknown_state"))
    with pytest.raises(InvalidGlobalStateError):
        detector.explain_deadlock(("unknown", "s1"))

    with pytest.raises(DeadlockError):
        DeadlockDetector(None)  # type: ignore[arg-type]
    with pytest.raises(DeadlockError):
        DeadlockDetector(pa, "not_an_analyzer")  # type: ignore[arg-type]

    other_pa = make_deadlock_free_system()
    other_analyzer = ReachabilityAnalyzer(other_pa)
    with pytest.raises(DeadlockError):
        DeadlockDetector(pa, other_analyzer)


# 10. Complete deadlock report
def test_complete_deadlock_report() -> None:
    pa = make_single_deadlock_system()
    analyzer = ReachabilityAnalyzer(pa)
    detector = DeadlockDetector(pa, analyzer)

    report = detector.get_deadlock_report()
    assert report["total_reachable_states"] == 4
    assert report["total_deadlock_states"] == 1
    assert report["deadlock_states"] == [("c1", "s1")]
    assert len(report["deadlock_details"]) == 1
    assert report["deadlock_details"][0]["global_state"] == ("c1", "s1")
    assert report["deadlock_free"] is False
    assert report["status"] == "DEADLOCK_DETECTED"
