"""Unit tests for the CommunicationProtocol simulation engine."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.protocol import (
    CommunicationProtocol,
    EventType,
    ProtocolError,
    ProtocolEvent,
)


def make_basic_protocol(
    timeout_limit: int = 2, max_retries: int = 2
) -> CommunicationProtocol:
    proto = CommunicationProtocol(
        timeout_limit=timeout_limit,
        max_retries=max_retries,
        name="TestProtocol",
    )
    proto.register_sender("alice", "secret-alice")
    proto.register_receiver("bob")
    return proto


# 1. Successful authentication
def test_successful_authentication() -> None:
    proto = make_basic_protocol()
    assert proto.authenticate("alice", "secret-alice") is True
    assert proto.get_sender("alice").authenticated is True

    events = proto.get_event_log()
    assert [e.event_type for e in events] == [
        EventType.AUTH_REQUEST,
        EventType.AUTH_SUCCESS,
    ]


# 2. Failed authentication
def test_failed_authentication() -> None:
    proto = make_basic_protocol()
    assert proto.authenticate("alice", "wrong-pass") is False
    assert proto.get_sender("alice").authenticated is False

    events = proto.get_event_log()
    assert [e.event_type for e in events] == [
        EventType.AUTH_REQUEST,
        EventType.AUTH_FAILURE,
    ]
    report = proto.verify()
    assert len(report["authentication_failures"]) == 1


# 3. Sending before authentication
def test_sending_before_authentication() -> None:
    proto = make_basic_protocol()
    assert proto.send_message("alice", "bob", "msg-1", "hello") is False
    assert not proto.get_receiver("bob").has_received("alice", "msg-1")

    report = proto.verify()
    assert report["valid_communication"] is False
    assert report["successful_completion"] is False
    assert len(report["authentication_violations"]) == 1
    assert len(report["invalid_sequences"]) == 1
    assert proto.get_event_log()[-1].event_type == EventType.PROTOCOL_ERROR


# 4. Successful message transmission
def test_successful_message_transmission() -> None:
    proto = make_basic_protocol()
    assert proto.authenticate("alice", "secret-alice") is True
    assert proto.send_message("alice", "bob", "msg-1", {"seq": 1}) is True

    tx = proto.get_transaction("alice", "msg-1")
    assert tx.sender_id == "alice"
    assert tx.receiver_id == "bob"
    assert tx.message_id == "msg-1"
    assert proto.get_receiver("bob").has_received("alice", "msg-1") is True

    report = proto.verify()
    assert report["valid_communication"] is True
    assert report["successful_completion"] is True


# 5. Successful acknowledgement
def test_successful_acknowledgement() -> None:
    proto = make_basic_protocol()
    proto.authenticate("alice", "secret-alice")
    proto.send_message("alice", "bob", "msg-1", "data", deliver_ack=False)

    tx = proto.get_transaction("alice", "msg-1")
    assert tx.acknowledged is False

    assert proto.acknowledge("bob", "alice", "msg-1") is True
    assert tx.acknowledged is True
    assert "msg-1" in proto.get_sender("alice").acknowledged_message_ids
    assert proto.verify()["successful_completion"] is True


# 6. Missing acknowledgement
def test_missing_acknowledgement() -> None:
    proto = make_basic_protocol(timeout_limit=3, max_retries=2)
    proto.authenticate("alice", "secret-alice")
    proto.send_message("alice", "bob", "msg-1", "data", deliver_ack=False)

    tx = proto.get_transaction("alice", "msg-1")
    assert tx.acknowledged is False
    assert proto.get_receiver("bob").has_received("alice", "msg-1") is True

    report = proto.verify()
    assert report["successful_completion"] is False
    assert report["pending_communications"] == [("alice", "bob", "msg-1")]


# 7. Timeout detection
def test_timeout_detection() -> None:
    proto = make_basic_protocol(timeout_limit=2, max_retries=2)
    proto.authenticate("alice", "secret-alice")
    proto.send_message("alice", "bob", "msg-1", "data", deliver_ack=False)

    # 1 tick is below timeout_limit=2
    assert proto.tick(1) == []
    assert proto.get_transaction("alice", "msg-1").timed_out is False

    # 2nd tick triggers timeout
    timeouts = proto.tick(1)
    assert len(timeouts) == 1
    assert timeouts[0].event_type == EventType.TIMEOUT
    assert timeouts[0].message_id == "msg-1"
    assert proto.get_transaction("alice", "msg-1").timed_out is True
    assert len(proto.verify()["timeout_events"]) == 1


# 8. Successful retransmission (and stopping after acknowledgement)
def test_successful_retransmission_and_stop_after_ack() -> None:
    proto = make_basic_protocol(timeout_limit=2, max_retries=2)
    proto.authenticate("alice", "secret-alice")
    # Initial transmission lost in transit
    proto.send_message(
        "alice", "bob", "msg-1", "payload", deliver_message=False, deliver_ack=False
    )

    proto.tick(2)
    assert proto.retransmit(
        "alice", "msg-1", deliver_message=True, deliver_ack=True
    ) is True

    tx = proto.get_transaction("alice", "msg-1")
    assert tx.retries == 1
    assert tx.attempts == 2
    assert tx.acknowledged is True

    # Cannot retransmit once acknowledged
    assert proto.retransmit("alice", "msg-1") is False

    report = proto.verify()
    assert len(report["retransmission_attempts"]) == 1
    assert report["completed_communications"] == [("alice", "bob", "msg-1")]
    assert report["failed_communications"] == []


# 9. Maximum retry limit
def test_maximum_retry_limit() -> None:
    proto = make_basic_protocol(timeout_limit=2, max_retries=2)
    proto.authenticate("alice", "secret-alice")
    proto.send_message(
        "alice", "bob", "msg-1", "payload", deliver_message=False, deliver_ack=False
    )

    # Retry 1
    proto.tick(2)
    assert proto.retransmit(
        "alice", "msg-1", deliver_message=False, deliver_ack=False
    ) is True

    # Retry 2 (max_retries=2 reached)
    proto.tick(2)
    assert proto.retransmit(
        "alice", "msg-1", deliver_message=False, deliver_ack=False
    ) is True

    # Timeout after final retry marks delivery as failed
    proto.tick(2)
    tx = proto.get_transaction("alice", "msg-1")
    assert tx.failed is True
    assert "msg-1" in proto.get_sender("alice").failed_message_ids

    # Further retransmission attempts are rejected
    assert proto.retransmit("alice", "msg-1") is False

    report = proto.verify()
    assert report["valid_communication"] is False
    assert report["successful_completion"] is False
    assert report["failed_communications"] == [("alice", "bob", "msg-1")]
    assert any(
        e.event_type == EventType.DELIVERY_FAILED for e in proto.get_event_log()
    )


# 10. Duplicate message handling
def test_duplicate_message_handling() -> None:
    proto = make_basic_protocol(timeout_limit=2, max_retries=2)
    proto.authenticate("alice", "secret-alice")
    # Receiver got the message, but ACK was dropped
    proto.send_message(
        "alice", "bob", "msg-dup", "once-only", deliver_message=True, deliver_ack=False
    )

    proto.tick(2)
    assert proto.retransmit(
        "alice", "msg-dup", deliver_message=True, deliver_ack=True
    ) is True

    receiver = proto.get_receiver("bob")
    assert len(receiver.received_messages) == 1
    assert receiver.duplicate_deliveries == [("alice", "msg-dup")]
    assert any(
        e.event_type == EventType.DUPLICATE_MESSAGE for e in proto.get_event_log()
    )


# 11. Multiple senders
def test_multiple_senders() -> None:
    proto = CommunicationProtocol(timeout_limit=2, max_retries=1)
    proto.register_sender("alice", "pw-a")
    proto.register_sender("charlie", "pw-c")
    proto.register_receiver("server")

    assert proto.authenticate("alice", "pw-a") is True
    assert proto.authenticate("charlie", "pw-c") is True

    assert proto.send_message("alice", "server", "m1", "from-alice") is True
    assert proto.send_message("charlie", "server", "m1", "from-charlie") is True

    server = proto.get_receiver("server")
    assert server.has_received("alice", "m1") is True
    assert server.has_received("charlie", "m1") is True
    assert len(server.received_messages) == 2
    assert proto.verify()["successful_completion"] is True


# 12. Multiple receivers
def test_multiple_receivers() -> None:
    proto = CommunicationProtocol(timeout_limit=2, max_retries=1)
    proto.register_sender("alice", "pw-a")
    proto.register_receiver("node-1")
    proto.register_receiver("node-2")

    assert proto.authenticate("alice", "pw-a") is True
    assert proto.send_message("alice", "node-1", "m-1", "to-1") is True
    assert proto.send_message("alice", "node-2", "m-2", "to-2") is True

    assert proto.get_receiver("node-1").has_received("alice", "m-1") is True
    assert proto.get_receiver("node-2").has_received("alice", "m-2") is True
    assert proto.get_receiver("node-1").has_received("alice", "m-2") is False
    assert proto.verify()["successful_completion"] is True


# 13. Invalid communication sequence
def test_invalid_communication_sequence() -> None:
    proto = make_basic_protocol(timeout_limit=3, max_retries=1)
    proto.authenticate("alice", "secret-alice")

    # Cannot acknowledge an unsent message
    assert proto.acknowledge("bob", "alice", "ghost-msg") is False

    # Cannot retransmit an unsent message
    assert proto.retransmit("alice", "ghost-msg") is False

    # Cannot retransmit before timeout
    proto.send_message("alice", "bob", "msg-1", "data", deliver_ack=False)
    assert proto.retransmit("alice", "msg-1") is False

    # Cannot initiate a new send_message with an existing message_id
    assert proto.send_message("alice", "bob", "msg-1", "dup-id") is False

    report = proto.verify()
    assert report["valid_communication"] is False
    assert len(report["invalid_sequences"]) == 4


# 14. Event log correctness & input validation
def test_event_log_correctness_and_validation() -> None:
    proto = make_basic_protocol(timeout_limit=1, max_retries=1)
    proto.authenticate("alice", "secret-alice")
    proto.send_message(
        "alice", "bob", "msg-1", "hello", deliver_message=False, deliver_ack=False
    )
    proto.tick(1)
    proto.retransmit("alice", "msg-1", deliver_message=True, deliver_ack=True)

    events = proto.get_event_log()
    assert all(isinstance(e, ProtocolEvent) for e in events)
    assert [e.step for e in events] == list(range(1, len(events) + 1))
    assert [e.event_type for e in events] == [
        EventType.AUTH_REQUEST,
        EventType.AUTH_SUCCESS,
        EventType.MESSAGE_SENT,
        EventType.TIMEOUT,
        EventType.RETRANSMISSION,
        EventType.MESSAGE_RECEIVED,
        EventType.ACK_SENT,
        EventType.ACK_RECEIVED,
    ]

    # Mutating returned log copy does not alter internal log
    events.clear()
    assert len(proto.get_event_log()) == 8

    # Invalid configuration and unknown participant checks
    with pytest.raises(ProtocolError):
        CommunicationProtocol(timeout_limit=0)
    with pytest.raises(ProtocolError):
        CommunicationProtocol(max_retries=-1)
    with pytest.raises(ProtocolError):
        proto.authenticate("unknown", "pw")
    with pytest.raises(ProtocolError):
        proto.tick(0)
