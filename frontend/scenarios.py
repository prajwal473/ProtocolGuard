"""Built-in demonstration scenarios using the real ProtocolGuard backend."""
from __future__ import annotations

from typing import List, Tuple

from core.dfa import DFA
from core.protocol import CommunicationProtocol


def build_deadlock_free_scenario() -> Tuple[str, List[DFA], CommunicationProtocol]:
    """Scenario A: Deadlock-free handshake with timeout recovery."""
    client = DFA(
        states={"c0", "c1", "c2", "c_unused"},
        alphabet={"send_req", "recv_ack"},
        transitions={
            ("c0", "send_req"): "c1",
            ("c1", "recv_ack"): "c2",
        },
        initial_state="c0",
        accepting_states={"c2"},
        name="Client",
    )
    server = DFA(
        states={"s0", "s1", "s2"},
        alphabet={"recv_req", "send_ack"},
        transitions={
            ("s0", "recv_req"): "s1",
            ("s1", "send_ack"): "s2",
        },
        initial_state="s0",
        accepting_states={"s2"},
        name="Server",
    )

    proto = CommunicationProtocol(
        timeout_limit=2,
        max_retries=2,
        name="ReliableHandshakeSim",
    )
    proto.register_sender("alice", "alice-secret")
    proto.register_sender("bob", "bob-secret")
    proto.register_receiver("gateway")
    proto.register_receiver("audit")

    proto.authenticate("alice", "alice-secret")
    proto.authenticate("bob", "bob-secret")

    # Simulate an initial ACK drop followed by timeout recovery
    proto.send_message(
        "alice", "gateway", "msg-1", "HELLO", deliver_message=True, deliver_ack=False
    )
    proto.tick(2)
    proto.retransmit("alice", "msg-1", deliver_message=True, deliver_ack=True)

    # Second sender transmits cleanly to second receiver
    proto.send_message(
        "bob", "audit", "msg-2", "STATUS_OK", deliver_message=True, deliver_ack=True
    )

    return "Scenario A: Deadlock-Free Handshake", [client, server], proto


def build_deadlock_failure_scenario() -> Tuple[str, List[DFA], CommunicationProtocol]:
    """Scenario B: Deadlocked server DFA + auth violation + retry exhaustion."""
    client = DFA(
        states={"c0", "c1", "c2"},
        alphabet={"send_req", "recv_ack"},
        transitions={
            ("c0", "send_req"): "c1",
            ("c1", "recv_ack"): "c2",
        },
        initial_state="c0",
        accepting_states={"c2"},
        name="Client",
    )
    faulty_server = DFA(
        states={"s0", "s1", "s2"},
        alphabet={"recv_req", "send_ack"},
        # Missing ("s1", "send_ack") -> "s2" leaves server stalled at s1
        transitions={("s0", "recv_req"): "s1"},
        initial_state="s0",
        accepting_states={"s2"},
        name="FaultyServer",
    )

    proto = CommunicationProtocol(
        timeout_limit=1,
        max_retries=1,
        name="FaultyProtocolSim",
    )
    proto.register_sender("alice", "alice-secret")
    proto.register_sender("eve", "eve-secret")
    proto.register_receiver("gateway")

    # Unauthenticated transmission attempt
    proto.send_message("eve", "gateway", "msg-forged", "SPOOF")

    # Authenticated sender experiences repeated packet loss past max_retries
    proto.authenticate("alice", "alice-secret")
    proto.send_message(
        "alice",
        "gateway",
        "msg-lost",
        "CRITICAL",
        deliver_message=False,
        deliver_ack=False,
    )
    proto.tick(1)
    proto.retransmit("alice", "msg-lost", deliver_message=False, deliver_ack=False)
    proto.tick(1)

    return (
        "Scenario B: Deadlock & Communication Failure",
        [client, faulty_server],
        proto,
    )
