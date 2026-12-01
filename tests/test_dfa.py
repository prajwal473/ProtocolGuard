"""Unit and integration tests for the ProtocolGuard DFA engine."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import DFA, Protocol, find_deadlocks, product
from core.dfa import DFAValidationError, InvalidSymbolError, UndefinedTransitionError


def build_handshake_dfa() -> DFA:
    """Create a sample partial DFA modeling a client handshake protocol."""
    return DFA(
        states={"q0", "q1", "q2"},
        alphabet={"req", "ack", "rst"},
        transitions={
            ("q0", "req"): "q1",
            ("q1", "ack"): "q2",
            ("q1", "rst"): "q0",
        },
        initial_state="q0",
        accepting_states={"q2"},
        name="HandshakeClient",
    )


# 1. Valid DFA construction
def test_valid_dfa_construction() -> None:
    dfa = build_handshake_dfa()
    dfa.validate()
    assert dfa.states == {"q0", "q1", "q2"}
    assert dfa.alphabet == {"req", "ack", "rst"}
    assert dfa.initial_state == "q0"
    assert dfa.accepting_states == {"q2"}
    assert dfa.name == "HandshakeClient"
    assert len(dfa.transitions) == 3


def test_valid_dfa_construction_formats_and_defaults() -> None:
    nested = DFA(
        states={"s0", "s1"},
        alphabet={"a", "b"},
        transitions={"s0": {"a": "s1"}, "s1": {"b": "s0"}},
        initial_state="s0",
        accepting_states={"s1"},
    )
    edge_list = DFA(
        states={"s0", "s1"},
        alphabet={"a", "b"},
        transitions=[("s0", "a", "s1"), ("s1", "b", "s0")],
        initial_state="s0",
        accepting_states={"s1"},
    )
    assert nested == edge_list
    assert nested.name == "DFA"

    no_accepting = DFA(
        states={"s0"},
        alphabet={"a"},
        transitions={},
        initial_state="s0",
        accepting_states=None,
    )
    assert no_accepting.accepting_states == set()


# 2. Invalid initial state
def test_invalid_initial_state() -> None:
    with pytest.raises(DFAValidationError, match="Initial state"):
        DFA(
            states={"q0", "q1"},
            alphabet={"a"},
            transitions={("q0", "a"): "q1"},
            initial_state="q99",
            accepting_states={"q1"},
        )


# 3. Invalid accepting state
def test_invalid_accepting_state() -> None:
    with pytest.raises(DFAValidationError, match="Accepting states"):
        DFA(
            states={"q0", "q1"},
            alphabet={"a"},
            transitions={("q0", "a"): "q1"},
            initial_state="q0",
            accepting_states={"q1", "q_ghost"},
        )


# 4. Invalid transition destination (and source)
def test_invalid_transition_destination() -> None:
    with pytest.raises(DFAValidationError, match="destination"):
        DFA(
            states={"q0", "q1"},
            alphabet={"a"},
            transitions={("q0", "a"): "q_missing"},
            initial_state="q0",
            accepting_states={"q1"},
        )


def test_invalid_transition_source() -> None:
    with pytest.raises(DFAValidationError, match="source"):
        DFA(
            states={"q0", "q1"},
            alphabet={"a"},
            transitions={("q_missing", "a"): "q1"},
            initial_state="q0",
            accepting_states={"q1"},
        )


# 5. Invalid transition symbol & determinism validation
def test_invalid_transition_symbol() -> None:
    with pytest.raises(InvalidSymbolError, match="alphabet"):
        DFA(
            states={"q0", "q1"},
            alphabet={"a"},
            transitions={("q0", "z"): "q1"},
            initial_state="q0",
            accepting_states={"q1"},
        )


def test_nondeterministic_transitions_rejected() -> None:
    with pytest.raises(DFAValidationError, match="Non-deterministic"):
        DFA(
            states={"q0", "q1", "q2"},
            alphabet={"a"},
            transitions={("q0", "a"): {"q1", "q2"}},
            initial_state="q0",
            accepting_states={"q2"},
        )

    with pytest.raises(DFAValidationError, match="Non-deterministic"):
        DFA(
            states={"q0", "q1", "q2"},
            alphabet={"a"},
            transitions=[("q0", "a", "q1"), ("q0", "a", "q2")],
            initial_state="q0",
            accepting_states={"q2"},
        )


def test_explicit_validate_after_mutation() -> None:
    dfa = build_handshake_dfa()
    dfa.initial_state = "unknown"
    with pytest.raises(DFAValidationError):
        dfa.validate()


# 6. Valid state transitions, enabled transitions, and transition table
def test_valid_state_transitions() -> None:
    dfa = build_handshake_dfa()
    assert dfa.transition("q0", "req") == "q1"
    assert dfa.transition("q1", "ack") == "q2"
    assert dfa.transition("q1", "rst") == "q0"


def test_get_enabled_transitions_and_table() -> None:
    dfa = build_handshake_dfa()
    assert dfa.get_enabled_transitions("q0") == {"req": "q1"}
    assert dfa.get_enabled_transitions("q1") == {"ack": "q2", "rst": "q0"}
    assert dfa.get_enabled_transitions("q2") == {}

    with pytest.raises(DFAValidationError):
        dfa.get_enabled_transitions("nonexistent")

    table = dfa.get_transition_table()
    assert table == {
        "q0": {"req": "q1"},
        "q1": {"ack": "q2", "rst": "q0"},
        "q2": {},
    }
    # Ensure mutating returned structures does not mutate the DFA
    table["q0"]["ack"] = "q2"
    assert ("q0", "ack") not in dfa.transitions


# 7. Invalid input sequence
def test_invalid_input_sequence() -> None:
    dfa = build_handshake_dfa()
    with pytest.raises(InvalidSymbolError):
        dfa.run(["req", "unknown_symbol"])
    with pytest.raises(InvalidSymbolError):
        dfa.accepts(["bad"])
    # Even after hitting a missing transition, invalid later symbols are rejected
    with pytest.raises(InvalidSymbolError):
        dfa.run(["ack", "not_in_sigma"])
    with pytest.raises(TypeError):
        dfa.run(None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        dfa.accepts(123)  # type: ignore[arg-type]


# 8. Accepted input sequence
def test_accepted_input_sequence() -> None:
    dfa = build_handshake_dfa()
    assert dfa.run(["req", "ack"]) is True
    assert dfa.accepts(["req", "ack"]) is True
    assert dfa.run(["req", "rst", "req", "ack"]) is True
    assert dfa.accepts(sym for sym in ["req", "ack"]) is True

    empty_accepting = DFA(
        states={"q0"},
        alphabet={"a"},
        transitions={},
        initial_state="q0",
        accepting_states={"q0"},
    )
    assert empty_accepting.run([]) is True
    assert empty_accepting.accepts([]) is True


# 9. Rejected input sequence
def test_rejected_input_sequence() -> None:
    dfa = build_handshake_dfa()
    # Ends in non-accepting state q1
    assert dfa.run(["req"]) is False
    assert dfa.accepts(["req"]) is False
    # Empty sequence ends in non-accepting q0
    assert dfa.run([]) is False
    assert dfa.accepts([]) is False
    # Valid symbol with undefined transition in partial DFA
    assert dfa.run(["ack"]) is False
    assert dfa.accepts(["req", "ack", "req"]) is False


# 10. Missing transition handling
def test_missing_transition_handling() -> None:
    dfa = build_handshake_dfa()
    # Missing transition is not auto-created
    assert ("q0", "ack") not in dfa.transitions
    with pytest.raises(UndefinedTransitionError):
        dfa.transition("q0", "ack")
    assert ("q0", "ack") not in dfa.transitions

    # Invalid state or invalid symbol in transition()
    with pytest.raises(DFAValidationError):
        dfa.transition("missing_state", "req")
    with pytest.raises(InvalidSymbolError):
        dfa.transition("q0", "invalid_sym")


# Existing ProtocolGuard integration checks
def _client() -> DFA:
    return DFA(
        {"c0", "c1", "c2"},
        {"req", "ack"},
        {("c0", "req"): "c1", ("c1", "ack"): "c2"},
        "c0",
        {"c2"},
        "client",
    )


def _server(ok: bool = True) -> DFA:
    transitions = {("s0", "req"): "s1"}
    if ok:
        transitions[("s1", "ack")] = "s2"
    return DFA({"s0", "s1", "s2"}, {"req", "ack"}, transitions, "s0", {"s2"}, "server")


def test_accepts() -> None:
    assert _client().accepts(["req", "ack"])
    assert not _client().accepts(["ack"])


def test_product_deadlock_free() -> None:
    assert find_deadlocks(product([_client(), _server()])) == []


def test_product_deadlock_detected() -> None:
    deadlocks = find_deadlocks(product([_client(), _server(ok=False)]))
    assert len(deadlocks) == 1 and deadlocks[0]["trace"] == ["req"]


def test_protocol_analyze() -> None:
    result = Protocol([_client(), _server()]).analyze()
    assert result["deadlock_free"] and result["reachable_states"] == 3
