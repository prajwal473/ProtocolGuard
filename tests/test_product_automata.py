"""Unit tests for the asynchronous ProductAutomaton engine."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.dfa import DFA, InvalidSymbolError, UndefinedTransitionError
from core.product_automata import (
    InvalidGlobalStateError,
    InvalidParticipantError,
    ProductAutomaton,
    ProductAutomatonError,
    ProductTransition,
)


def make_client() -> DFA:
    return DFA(
        states={"c0", "c1", "c2"},
        alphabet={"send_req", "recv_ack", "ping"},
        transitions={
            ("c0", "send_req"): "c1",
            ("c0", "ping"): "c0",
            ("c1", "recv_ack"): "c2",
        },
        initial_state="c0",
        accepting_states={"c2"},
        name="Client",
    )


def make_server() -> DFA:
    return DFA(
        states={"s0", "s1", "s2"},
        alphabet={"recv_req", "send_ack", "ping"},
        transitions={
            ("s0", "recv_req"): "s1",
            ("s0", "ping"): "s0",
            ("s1", "send_ack"): "s2",
        },
        initial_state="s0",
        accepting_states={"s2"},
        name="Server",
    )


def make_channel(name: str = "Channel") -> DFA:
    return DFA(
        states={"empty", "full"},
        alphabet={"put", "get"},
        transitions={
            ("empty", "put"): "full",
            ("full", "get"): "empty",
        },
        initial_state="empty",
        accepting_states={"empty"},
        name=name,
    )


# 1. Product construction with two DFAs
def test_product_construction_two_dfas() -> None:
    client = make_client()
    server = make_server()
    pa = ProductAutomaton([client, server], name="ClientServer")

    assert pa.name == "ClientServer"
    assert pa.num_participants == 2
    assert pa.automata == (client, server)
    assert pa.alphabet == {"send_req", "recv_ack", "recv_req", "send_ack", "ping"}


# 2. Product construction with four DFAs
def test_product_construction_four_dfas() -> None:
    p0 = make_client()
    p1 = make_server()
    p2 = make_channel("ChanReq")
    p3 = make_channel("ChanAck")
    pa = ProductAutomaton([p0, p1, p2, p3])

    assert pa.name == "ProductAutomaton"
    assert pa.num_participants == 4
    assert pa.initial_state() == ("c0", "s0", "empty", "empty")


# 3. Initial global state
def test_initial_global_state() -> None:
    pa = ProductAutomaton([make_client(), make_server()])
    init = pa.initial_state()

    assert isinstance(init, tuple)
    assert init == ("c0", "s0")


# 4. Valid global transitions
def test_valid_global_transitions() -> None:
    pa = ProductAutomaton([make_client(), make_server()])
    s0 = pa.initial_state()
    s1 = pa.transition(s0, 0, "send_req")
    s2 = pa.transition(s1, 1, "recv_req")
    s3 = pa.transition(s2, 0, "recv_ack")
    s4 = pa.transition(s3, 1, "send_ack")

    assert s1 == ("c1", "s0")
    assert s2 == ("c1", "s1")
    assert s3 == ("c2", "s1")
    assert s4 == ("c2", "s2")
    # Original tuple remained immutable
    assert s0 == ("c0", "s0")


# 5. Independent participant transitions (no forced synchronization on shared symbol)
def test_independent_participant_transitions() -> None:
    a0 = DFA(
        states={"a0", "a1"},
        alphabet={"shared"},
        transitions={("a0", "shared"): "a1"},
        initial_state="a0",
        accepting_states={"a1"},
        name="A0",
    )
    a1 = DFA(
        states={"b0", "b1"},
        alphabet={"shared"},
        transitions={("b0", "shared"): "b1"},
        initial_state="b0",
        accepting_states={"b1"},
        name="A1",
    )
    pa = ProductAutomaton([a0, a1])

    # Taking "shared" on participant 0 does NOT move participant 1
    after_p0 = pa.transition(("a0", "b0"), 0, "shared")
    assert after_p0 == ("a1", "b0")

    # Taking "shared" on participant 1 does NOT move participant 0
    after_p1 = pa.transition(("a0", "b0"), 1, "shared")
    assert after_p1 == ("a0", "b1")


# 6. Unchanged states of other participants
def test_unchanged_states_of_other_participants() -> None:
    pa = ProductAutomaton([make_client(), make_server(), make_channel("C1"), make_channel("C2")])
    state = ("c0", "s1", "empty", "full")

    next_state = pa.transition(state, 2, "put")
    assert next_state == ("c0", "s1", "full", "full")
    assert next_state[0] == state[0]
    assert next_state[1] == state[1]
    assert next_state[3] == state[3]


# 7. Accepting global state
def test_accepting_global_state() -> None:
    pa = ProductAutomaton([make_client(), make_server()])
    assert pa.is_accepting(("c2", "s2")) is True


# 8. Non-accepting global state
def test_non_accepting_global_state() -> None:
    pa = ProductAutomaton([make_client(), make_server()])
    assert pa.is_accepting(("c0", "s0")) is False
    assert pa.is_accepting(("c2", "s0")) is False
    assert pa.is_accepting(("c0", "s2")) is False


# 9. Invalid participant index
def test_invalid_participant_index() -> None:
    pa = ProductAutomaton([make_client(), make_server()])
    init = pa.initial_state()

    with pytest.raises(InvalidParticipantError):
        pa.transition(init, -1, "send_req")
    with pytest.raises(InvalidParticipantError):
        pa.transition(init, 2, "send_req")
    with pytest.raises(InvalidParticipantError):
        pa.transition(init, "0", "send_req")  # type: ignore[arg-type]
    with pytest.raises(InvalidParticipantError):
        pa.transition(init, True, "send_req")  # type: ignore[arg-type]


# 10. Invalid transition (unknown symbol, undefined move, invalid global state)
def test_invalid_transition_and_invalid_global_states() -> None:
    pa = ProductAutomaton([make_client(), make_server()])
    init = pa.initial_state()

    # Symbol not in participant 0's alphabet
    with pytest.raises(InvalidSymbolError):
        pa.transition(init, 0, "recv_req")

    # Symbol in participant 0's alphabet, but undefined in state c0
    with pytest.raises(UndefinedTransitionError):
        pa.transition(init, 0, "recv_ack")

    # Non-tuple global state
    with pytest.raises(InvalidGlobalStateError):
        pa.transition(["c0", "s0"], 0, "send_req")  # type: ignore[arg-type]

    # Wrong arity global state
    with pytest.raises(InvalidGlobalStateError):
        pa.get_enabled_transitions(("c0",))

    # Unknown component state in global state
    with pytest.raises(InvalidGlobalStateError):
        pa.is_accepting(("c_unknown", "s0"))


# 11. Empty automata input (and invalid constructor inputs)
def test_empty_automata_input() -> None:
    with pytest.raises(ProductAutomatonError):
        ProductAutomaton([])
    with pytest.raises(ProductAutomatonError):
        ProductAutomaton(None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        ProductAutomaton(["not_a_dfa"])  # type: ignore[list-item]


# 12. Multiple transitions from a global state
def test_multiple_transitions_from_global_state() -> None:
    pa = ProductAutomaton([make_client(), make_server()])
    enabled = pa.get_enabled_transitions(("c0", "s0"))

    expected = {
        ProductTransition(0, "send_req", ("c1", "s0")),
        ProductTransition(0, "ping", ("c0", "s0")),
        ProductTransition(1, "recv_req", ("c0", "s1")),
        ProductTransition(1, "ping", ("c0", "s0")),
    }
    assert len(enabled) == 4
    assert set(enabled) == expected

    # Deadlocked / sink global state has no enabled transitions
    assert pa.get_enabled_transitions(("c2", "s2")) == []
