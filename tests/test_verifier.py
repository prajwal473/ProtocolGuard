"""Integration and unit tests for the unified ProtocolVerifier layer."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.dfa import DFA
from core.protocol import CommunicationProtocol, EventType
from core.verifier import ProtocolVerifier, VerificationReport, VerifierError


def make_clean_participants() -> list[DFA]:
    """Two participant DFAs with an unreachable state and a clean accepting sink."""
    client = DFA(
        states={"c0", "c1", "c_unused"},
        alphabet={"send_req"},
        transitions={("c0", "send_req"): "c1"},
        initial_state="c0",
        accepting_states={"c1"},
        name="Client",
    )
    server = DFA(
        states={"s0", "s1"},
        alphabet={"send_ack"},
        transitions={("s0", "send_ack"): "s1"},
        initial_state="s0",
        accepting_states={"s1"},
        name="Server",
    )
    return [client, server]


def make_deadlocking_participants() -> list[DFA]:
    """Two participant DFAs where Server stalls in a non-accepting state."""
    client = DFA(
        states={"c0", "c1"},
        alphabet={"send_req"},
        transitions={("c0", "send_req"): "c1"},
        initial_state="c0",
        accepting_states={"c1"},
        name="Client",
    )
    server = DFA(
        states={"s0", "s1", "s2"},
        alphabet={"recv_req", "send_ack"},
        transitions={("s0", "recv_req"): "s1"},
        initial_state="s0",
        accepting_states={"s2"},
        name="Server",
    )
    return [client, server]


def test_formal_verification_deadlock_free_without_simulation() -> None:
    participants = make_clean_participants()
    verifier = ProtocolVerifier(participants, name="CleanSystem")
    report = verifier.verify()

    assert isinstance(report, VerificationReport)
    assert report.verification_status == "VERIFIED"
    assert report.passed is True
    assert report.num_participants == 2
    assert report.participant_names == ("Client", "Server")
    assert report.initial_state == ("c0", "s0")
    assert report.total_possible_states == 6
    assert report.total_reachable_states == 4
    assert report.total_unreachable_states == 2
    assert report.unreachable_states == {("c_unused", "s0"), ("c_unused", "s1")}
    assert report.deadlock_free is True
    assert report.deadlock_states == []

    # Honest reporting when communication simulation is not attached
    assert report.simulation_included is False
    assert report.communication_valid is None
    assert report.communication_completed is None
    assert report.authentication_violations == []
    assert report.timeout_events == []
    assert report.retransmission_attempts == []
    assert report.failed_communications == []


def test_formal_verification_detects_deadlock_and_shortest_path() -> None:
    verifier = ProtocolVerifier(make_deadlocking_participants(), name="DeadlockSys")
    report = verifier.verify()

    assert report.verification_status == "FAILED_DEADLOCK"
    assert report.passed is False
    assert report.deadlock_free is False
    assert report.deadlock_states == [("c1", "s1")]
    assert len(report.deadlock_details) == 1
    assert "Server='s1'" in report.deadlock_details[0]["reason"]

    path = verifier.get_shortest_path(("c1", "s1"))
    assert path is not None
    assert len(path) == 2
    assert len(verifier.get_transition_graph()) == report.total_reachable_states


def test_four_participant_verification() -> None:
    def node(name: str, stalled: bool = False) -> DFA:
        transitions = {} if stalled else {("init", "go"): "done"}
        return DFA(
            states={"init", "done"},
            alphabet={"go"},
            transitions=transitions,
            initial_state="init",
            accepting_states={"done"},
            name=name,
        )

    verifier = ProtocolVerifier(
        [node("N1"), node("N2"), node("N3"), node("N4")],
        name="FourNodes",
    )
    report = verifier.verify()
    assert report.num_participants == 4
    assert report.total_possible_states == 16
    assert report.total_reachable_states == 16
    assert report.total_unreachable_states == 0
    assert report.deadlock_free is True
    assert report.verification_status == "VERIFIED"


def test_integrated_verification_with_successful_simulation() -> None:
    proto = CommunicationProtocol(timeout_limit=2, max_retries=2, name="Handshake")
    proto.register_sender("alice", "pw")
    proto.register_receiver("bob")
    assert proto.authenticate("alice", "pw") is True
    assert proto.send_message(
        "alice", "bob", "m1", "req", deliver_message=False, deliver_ack=False
    ) is True
    proto.tick(2)
    assert proto.retransmit("alice", "m1", deliver_message=True, deliver_ack=True) is True

    verifier = ProtocolVerifier(
        make_clean_participants(),
        communication_protocol=proto,
        name="IntegratedClean",
    )
    report = verifier.verify()

    assert report.verification_status == "VERIFIED"
    assert report.passed is True
    assert report.deadlock_free is True
    assert report.simulation_included is True
    assert report.communication_valid is True
    assert report.communication_completed is True
    assert report.authentication_violations == []
    assert len(report.timeout_events) == 1
    assert report.timeout_events[0].event_type == EventType.TIMEOUT
    assert len(report.retransmission_attempts) == 1
    assert report.retransmission_attempts[0].event_type == EventType.RETRANSMISSION
    assert report.failed_communications == []


def test_integrated_verification_with_auth_violation_and_failed_comm() -> None:
    proto = CommunicationProtocol(timeout_limit=1, max_retries=1)
    proto.register_sender("alice", "pw")
    proto.register_sender("eve", "pw-eve")
    proto.register_receiver("bob")

    # Authentication violation by eve
    assert proto.send_message("eve", "bob", "m-bad", "forged") is False

    # Timeout + max retries exceeded by alice
    assert proto.authenticate("alice", "pw") is True
    proto.send_message(
        "alice", "bob", "m-fail", "data", deliver_message=False, deliver_ack=False
    )
    proto.tick(1)
    proto.retransmit("alice", "m-fail", deliver_message=False, deliver_ack=False)
    proto.tick(1)

    verifier = ProtocolVerifier(make_clean_participants())
    report = verifier.verify(communication_protocol=proto)

    assert report.verification_status == "FAILED_COMMUNICATION"
    assert report.passed is False
    assert report.deadlock_free is True
    assert report.simulation_included is True
    assert report.communication_valid is False
    assert len(report.authentication_violations) == 1
    assert report.authentication_violations[0]["sender_id"] == "eve"
    assert len(report.timeout_events) == 2
    assert len(report.retransmission_attempts) == 1
    assert report.failed_communications == [("alice", "bob", "m-fail")]


def test_combined_deadlock_and_communication_failure() -> None:
    proto = CommunicationProtocol(timeout_limit=1, max_retries=0)
    proto.register_sender("alice", "pw")
    proto.register_receiver("bob")
    # Unauthenticated send
    proto.send_message("alice", "bob", "m1", "x")

    verifier = ProtocolVerifier(
        make_deadlocking_participants(),
        communication_protocol=proto,
        name="BothBroken",
    )
    report = verifier.verify()

    assert report.verification_status == "FAILED_DEADLOCK_AND_COMMUNICATION"
    assert report.passed is False
    assert report.deadlock_free is False
    assert report.communication_valid is False
    assert len(report.deadlock_states) == 1
    assert len(report.authentication_violations) == 1


def test_report_to_dict_contains_all_required_fields() -> None:
    verifier = ProtocolVerifier(make_clean_participants())
    data = verifier.verify().to_dict()

    expected_keys = {
        "name",
        "verification_status",
        "passed",
        "num_participants",
        "participant_names",
        "initial_state",
        "total_possible_states",
        "total_reachable_states",
        "total_unreachable_states",
        "reachable_states",
        "unreachable_states",
        "deadlock_states",
        "deadlock_details",
        "deadlock_free",
        "simulation_included",
        "communication_valid",
        "communication_completed",
        "authentication_violations",
        "invalid_sequences",
        "timeout_events",
        "retransmission_attempts",
        "failed_communications",
        "pending_communications",
        "total_communication_events",
    }
    assert expected_keys.issubset(data.keys())


def test_invalid_configurations_and_error_handling() -> None:
    with pytest.raises(VerifierError):
        ProtocolVerifier([])
    with pytest.raises(VerifierError):
        ProtocolVerifier(None)  # type: ignore[arg-type]
    with pytest.raises(VerifierError):
        ProtocolVerifier(["not_a_dfa"])  # type: ignore[list-item]
    with pytest.raises(VerifierError):
        ProtocolVerifier(make_clean_participants(), name="   ")
    with pytest.raises(VerifierError):
        ProtocolVerifier(
            make_clean_participants(),
            communication_protocol="not_a_protocol",  # type: ignore[arg-type]
        )

    verifier = ProtocolVerifier(make_clean_participants())
    with pytest.raises(VerifierError):
        verifier.verify(communication_protocol="bad")  # type: ignore[arg-type]
    with pytest.raises(VerifierError):
        verifier.get_shortest_path(("invalid_state", "s0"))

    # Invalid participant DFA caught gracefully during configuration
    mutated = make_clean_participants()
    mutated[0].initial_state = "nonexistent"
    with pytest.raises(VerifierError):
        ProtocolVerifier(mutated)


def test_pending_communication_marks_verification_failed() -> None:
    proto = CommunicationProtocol(timeout_limit=3, max_retries=1)
    proto.register_sender("alice", "pw")
    proto.register_receiver("bob")
    proto.authenticate("alice", "pw")
    proto.send_message("alice", "bob", "m-pending", "data", deliver_ack=False)

    verifier = ProtocolVerifier(make_clean_participants(), communication_protocol=proto)
    report = verifier.verify()

    assert report.simulation_included is True
    assert report.communication_valid is True
    assert report.communication_completed is False
    assert report.pending_communications == [("alice", "bob", "m-pending")]
    assert report.passed is False
    assert report.verification_status == "FAILED_COMMUNICATION"
