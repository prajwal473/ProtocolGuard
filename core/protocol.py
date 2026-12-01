"""Communication protocol simulation and formal protocol wrapper for ProtocolGuard.

Provides:
- ``CommunicationProtocol``, ``Sender``, ``Receiver``, ``ProtocolEvent``, and
  supporting structures for deterministic multi-sender/multi-receiver protocol
  simulation (authentication, transmission, acknowledgement, timeout,
  retransmission, event logging, and verification).
- ``Protocol``: Existing DFA-based system model preserved for compatibility
  with existing verification modules and API endpoints.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

from .deadlock import find_deadlocks
from .dfa import DFA
from .product_automata import product
from .reachability import reachable_states


class ProtocolError(ValueError):
    """Base exception for invalid protocol configuration or invalid inputs."""


class EventType(str, Enum):
    """Enumeration of deterministic protocol simulation event types."""

    AUTH_REQUEST = "AUTH_REQUEST"
    AUTH_SUCCESS = "AUTH_SUCCESS"
    AUTH_FAILURE = "AUTH_FAILURE"
    MESSAGE_SENT = "MESSAGE_SENT"
    MESSAGE_RECEIVED = "MESSAGE_RECEIVED"
    DUPLICATE_MESSAGE = "DUPLICATE_MESSAGE"
    ACK_SENT = "ACK_SENT"
    ACK_RECEIVED = "ACK_RECEIVED"
    TIMEOUT = "TIMEOUT"
    RETRANSMISSION = "RETRANSMISSION"
    DELIVERY_FAILED = "DELIVERY_FAILED"
    PROTOCOL_ERROR = "PROTOCOL_ERROR"


@dataclass(frozen=True)
class ProtocolEvent:
    """Immutable record of a single event in the protocol simulation."""

    step: int
    event_type: EventType
    sender_id: Optional[str] = None
    receiver_id: Optional[str] = None
    message_id: Optional[str] = None
    attempt: Optional[int] = None
    status: str = "INFO"
    details: str = ""


@dataclass
class Sender:
    """Protocol sender participant maintaining authentication and send state."""

    sender_id: str
    credential: str
    authenticated: bool = False
    auth_attempts: int = 0
    sent_message_ids: List[str] = field(default_factory=list)
    acknowledged_message_ids: Set[str] = field(default_factory=set)
    failed_message_ids: Set[str] = field(default_factory=set)

    def authenticate(self, provided_credential: str) -> bool:
        """Validate ``provided_credential`` and update authentication state."""
        self.auth_attempts += 1
        if isinstance(provided_credential, str) and (
            provided_credential == self.credential
        ):
            self.authenticated = True
            return True
        self.authenticated = False
        return False

    def record_send(self, message_id: str) -> None:
        """Record an outgoing message ID if not already tracked."""
        if message_id not in self.sent_message_ids:
            self.sent_message_ids.append(message_id)

    def process_ack(self, message_id: str) -> bool:
        """Mark ``message_id`` as acknowledged; return False if already acked."""
        if message_id in self.acknowledged_message_ids:
            return False
        self.acknowledged_message_ids.add(message_id)
        return True

    def mark_failed(self, message_id: str) -> None:
        """Mark ``message_id`` as permanently failed after retry exhaustion."""
        self.failed_message_ids.add(message_id)


@dataclass
class Receiver:
    """Protocol receiver participant with duplicate message prevention."""

    receiver_id: str
    received_messages: Dict[Tuple[str, str], Any] = field(default_factory=dict)
    acknowledged_keys: Set[Tuple[str, str]] = field(default_factory=set)
    duplicate_deliveries: List[Tuple[str, str]] = field(default_factory=list)

    def receive_message(
        self, sender_id: str, message_id: str, payload: Any = None
    ) -> bool:
        """Process an incoming message while preventing duplicate processing.

        Returns:
            True if this is the first receipt of ``(sender_id, message_id)``,
            or False if it is a duplicate delivery.
        """
        key = (sender_id, message_id)
        if key in self.received_messages:
            self.duplicate_deliveries.append(key)
            return False
        self.received_messages[key] = payload
        self.acknowledged_keys.add(key)
        return True

    def has_received(self, sender_id: str, message_id: str) -> bool:
        """Return True if ``(sender_id, message_id)`` has been received."""
        return (sender_id, message_id) in self.received_messages


@dataclass
class MessageTransaction:
    """Tracks delivery, timeout, and retransmission state for one message."""

    sender_id: str
    receiver_id: str
    message_id: str
    payload: Any = None
    attempts: int = 0
    retries: int = 0
    ticks_waiting: int = 0
    timed_out: bool = False
    acknowledged: bool = False
    failed: bool = False
    delivered_to_receiver: bool = False


class CommunicationProtocol:
    """Deterministic simulator and verifier for communication protocols.

    Supports multiple senders and receivers, mandatory sender authentication,
    message transmission with sequence validation, acknowledgements, duplicate
    prevention, deterministic timeouts, bounded retransmissions, full event
    logging, and structured verification summaries.
    """

    def __init__(
        self,
        timeout_limit: int = 3,
        max_retries: int = 2,
        name: str = "CommunicationProtocol",
    ) -> None:
        """Initialize the communication protocol simulator.

        Args:
            timeout_limit: Logical ticks before an unacknowledged message times
                out (must be >= 1).
            max_retries: Maximum number of retransmissions allowed after initial
                transmission (must be >= 0).
            name: Human-readable protocol name.

        Raises:
            ProtocolError: If ``timeout_limit`` or ``max_retries`` is invalid.
        """
        if isinstance(timeout_limit, bool) or not isinstance(timeout_limit, int):
            raise ProtocolError("timeout_limit must be an integer.")
        if timeout_limit < 1:
            raise ProtocolError("timeout_limit must be at least 1.")
        if isinstance(max_retries, bool) or not isinstance(max_retries, int):
            raise ProtocolError("max_retries must be an integer.")
        if max_retries < 0:
            raise ProtocolError("max_retries must be non-negative.")

        self.name: str = name
        self.timeout_limit: int = timeout_limit
        self.max_retries: int = max_retries
        self.senders: Dict[str, Sender] = {}
        self.receivers: Dict[str, Receiver] = {}
        self._transactions: Dict[Tuple[str, str], MessageTransaction] = {}
        self._events: List[ProtocolEvent] = []
        self._step_counter: int = 0
        self._invalid_sequences: List[Dict[str, Any]] = []
        self._auth_violations: List[Dict[str, Any]] = []
        self._auth_failures: List[Dict[str, Any]] = []

    def _log_event(
        self,
        event_type: EventType,
        sender_id: Optional[str] = None,
        receiver_id: Optional[str] = None,
        message_id: Optional[str] = None,
        attempt: Optional[int] = None,
        status: str = "INFO",
        details: str = "",
    ) -> ProtocolEvent:
        """Append a deterministic event entry to the protocol log."""
        self._step_counter += 1
        event = ProtocolEvent(
            step=self._step_counter,
            event_type=event_type,
            sender_id=sender_id,
            receiver_id=receiver_id,
            message_id=message_id,
            attempt=attempt,
            status=status,
            details=details,
        )
        self._events.append(event)
        return event

    @staticmethod
    def _validate_non_empty_id(value: str, label: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise ProtocolError(f"{label} must be a non-empty string.")

    def register_sender(self, sender_id: str, credential: str) -> Sender:
        """Register a new sender participant with an authentication credential."""
        self._validate_non_empty_id(sender_id, "sender_id")
        self._validate_non_empty_id(credential, "credential")
        if sender_id in self.senders:
            raise ProtocolError(f"Sender {sender_id!r} is already registered.")
        sender = Sender(sender_id=sender_id, credential=credential)
        self.senders[sender_id] = sender
        return sender

    def register_receiver(self, receiver_id: str) -> Receiver:
        """Register a new receiver participant."""
        self._validate_non_empty_id(receiver_id, "receiver_id")
        if receiver_id in self.receivers:
            raise ProtocolError(f"Receiver {receiver_id!r} is already registered.")
        receiver = Receiver(receiver_id=receiver_id)
        self.receivers[receiver_id] = receiver
        return receiver

    def get_sender(self, sender_id: str) -> Sender:
        """Return a registered Sender or raise ProtocolError."""
        if sender_id not in self.senders:
            raise ProtocolError(f"Unknown sender {sender_id!r}.")
        return self.senders[sender_id]

    def get_receiver(self, receiver_id: str) -> Receiver:
        """Return a registered Receiver or raise ProtocolError."""
        if receiver_id not in self.receivers:
            raise ProtocolError(f"Unknown receiver {receiver_id!r}.")
        return self.receivers[receiver_id]

    def authenticate(self, sender_id: str, credential: str) -> bool:
        """Authenticate a registered sender using the supplied credential."""
        sender = self.get_sender(sender_id)
        self._log_event(
            EventType.AUTH_REQUEST,
            sender_id=sender_id,
            status="INFO",
            details=f"Authentication requested for sender {sender_id!r}.",
        )
        if sender.authenticate(credential):
            self._log_event(
                EventType.AUTH_SUCCESS,
                sender_id=sender_id,
                status="SUCCESS",
                details=f"Sender {sender_id!r} authenticated successfully.",
            )
            return True

        failure_detail = f"Authentication failed for sender {sender_id!r}."
        self._log_event(
            EventType.AUTH_FAILURE,
            sender_id=sender_id,
            status="FAILURE",
            details=failure_detail,
        )
        self._auth_failures.append(
            {"sender_id": sender_id, "step": self._step_counter, "details": failure_detail}
        )
        return False

    def _deliver_to_receiver(
        self,
        tx: MessageTransaction,
        sender: Sender,
        receiver: Receiver,
        deliver_message: bool,
        deliver_ack: bool,
    ) -> None:
        """Deliver a transmission (or retransmission) and process optional ACK."""
        if not deliver_message:
            return

        is_new = receiver.receive_message(tx.sender_id, tx.message_id, tx.payload)
        tx.delivered_to_receiver = True
        if is_new:
            self._log_event(
                EventType.MESSAGE_RECEIVED,
                sender_id=tx.sender_id,
                receiver_id=tx.receiver_id,
                message_id=tx.message_id,
                attempt=tx.attempts,
                status="SUCCESS",
                details="Message received and accepted.",
            )
        else:
            self._log_event(
                EventType.DUPLICATE_MESSAGE,
                sender_id=tx.sender_id,
                receiver_id=tx.receiver_id,
                message_id=tx.message_id,
                attempt=tx.attempts,
                status="WARNING",
                details="Duplicate message detected; payload not re-processed.",
            )

        self._log_event(
            EventType.ACK_SENT,
            sender_id=tx.sender_id,
            receiver_id=tx.receiver_id,
            message_id=tx.message_id,
            attempt=tx.attempts,
            status="INFO",
            details="Acknowledgement sent by receiver.",
        )

        if deliver_ack:
            tx.acknowledged = True
            tx.timed_out = False
            tx.ticks_waiting = 0
            sender.process_ack(tx.message_id)
            self._log_event(
                EventType.ACK_RECEIVED,
                sender_id=tx.sender_id,
                receiver_id=tx.receiver_id,
                message_id=tx.message_id,
                attempt=tx.attempts,
                status="SUCCESS",
                details="Acknowledgement processed by sender.",
            )

    def send_message(
        self,
        sender_id: str,
        receiver_id: str,
        message_id: str,
        payload: Any = None,
        *,
        deliver_message: bool = True,
        deliver_ack: bool = True,
    ) -> bool:
        """Initiate transmission of a message from sender to receiver.

        Returns:
            True if the transmission was validly initiated, False if rejected
            due to authentication or sequence violations.
        """
        sender = self.get_sender(sender_id)
        receiver = self.get_receiver(receiver_id)
        self._validate_non_empty_id(message_id, "message_id")

        if not sender.authenticated:
            reason = (
                f"Unauthenticated sender {sender_id!r} attempted to send "
                f"message {message_id!r}."
            )
            self._log_event(
                EventType.PROTOCOL_ERROR,
                sender_id=sender_id,
                receiver_id=receiver_id,
                message_id=message_id,
                status="FAILURE",
                details=reason,
            )
            violation = {
                "sender_id": sender_id,
                "receiver_id": receiver_id,
                "message_id": message_id,
                "step": self._step_counter,
                "reason": reason,
            }
            self._auth_violations.append(violation)
            self._invalid_sequences.append(violation)
            return False

        key = (sender_id, message_id)
        if key in self._transactions:
            reason = (
                f"Invalid sequence: message {message_id!r} from {sender_id!r} "
                "was already initiated."
            )
            self._log_event(
                EventType.PROTOCOL_ERROR,
                sender_id=sender_id,
                receiver_id=receiver_id,
                message_id=message_id,
                status="FAILURE",
                details=reason,
            )
            self._invalid_sequences.append(
                {
                    "sender_id": sender_id,
                    "receiver_id": receiver_id,
                    "message_id": message_id,
                    "step": self._step_counter,
                    "reason": reason,
                }
            )
            return False

        tx = MessageTransaction(
            sender_id=sender_id,
            receiver_id=receiver_id,
            message_id=message_id,
            payload=payload,
            attempts=1,
        )
        self._transactions[key] = tx
        sender.record_send(message_id)

        self._log_event(
            EventType.MESSAGE_SENT,
            sender_id=sender_id,
            receiver_id=receiver_id,
            message_id=message_id,
            attempt=1,
            status="INFO",
            details="Initial message transmission sent.",
        )

        self._deliver_to_receiver(
            tx=tx,
            sender=sender,
            receiver=receiver,
            deliver_message=deliver_message,
            deliver_ack=deliver_ack,
        )
        return True

    def acknowledge(
        self, receiver_id: str, sender_id: str, message_id: str
    ) -> bool:
        """Manually deliver an acknowledgement for a received message."""
        receiver = self.get_receiver(receiver_id)
        sender = self.get_sender(sender_id)
        self._validate_non_empty_id(message_id, "message_id")

        key = (sender_id, message_id)
        tx = self._transactions.get(key)
        if (
            tx is None
            or tx.receiver_id != receiver_id
            or not receiver.has_received(sender_id, message_id)
        ):
            reason = (
                f"Invalid sequence: receiver {receiver_id!r} cannot acknowledge "
                f"unreceived message {message_id!r} from {sender_id!r}."
            )
            self._log_event(
                EventType.PROTOCOL_ERROR,
                sender_id=sender_id,
                receiver_id=receiver_id,
                message_id=message_id,
                status="FAILURE",
                details=reason,
            )
            self._invalid_sequences.append(
                {
                    "sender_id": sender_id,
                    "receiver_id": receiver_id,
                    "message_id": message_id,
                    "step": self._step_counter,
                    "reason": reason,
                }
            )
            return False

        if tx.failed:
            reason = (
                f"Invalid sequence: cannot acknowledge failed message {message_id!r}."
            )
            self._log_event(
                EventType.PROTOCOL_ERROR,
                sender_id=sender_id,
                receiver_id=receiver_id,
                message_id=message_id,
                status="FAILURE",
                details=reason,
            )
            self._invalid_sequences.append(
                {
                    "sender_id": sender_id,
                    "receiver_id": receiver_id,
                    "message_id": message_id,
                    "step": self._step_counter,
                    "reason": reason,
                }
            )
            return False

        if tx.acknowledged:
            return False

        tx.acknowledged = True
        tx.timed_out = False
        tx.ticks_waiting = 0
        sender.process_ack(message_id)
        self._log_event(
            EventType.ACK_RECEIVED,
            sender_id=sender_id,
            receiver_id=receiver_id,
            message_id=message_id,
            attempt=tx.attempts,
            status="SUCCESS",
            details="Delayed acknowledgement received and processed.",
        )
        return True

    def tick(self, steps: int = 1) -> List[ProtocolEvent]:
        """Advance logical simulation time and trigger timeouts when due."""
        if isinstance(steps, bool) or not isinstance(steps, int) or steps < 1:
            raise ProtocolError("steps must be a positive integer.")

        triggered_timeouts: List[ProtocolEvent] = []
        for _ in range(steps):
            for tx in self._transactions.values():
                if tx.acknowledged or tx.failed or tx.timed_out:
                    continue
                tx.ticks_waiting += 1
                if tx.ticks_waiting >= self.timeout_limit:
                    tx.timed_out = True
                    timeout_event = self._log_event(
                        EventType.TIMEOUT,
                        sender_id=tx.sender_id,
                        receiver_id=tx.receiver_id,
                        message_id=tx.message_id,
                        attempt=tx.attempts,
                        status="WARNING",
                        details=(
                            f"Acknowledgement timeout after {tx.ticks_waiting} tick(s)."
                        ),
                    )
                    triggered_timeouts.append(timeout_event)

                    if tx.retries >= self.max_retries:
                        tx.failed = True
                        self.senders[tx.sender_id].mark_failed(tx.message_id)
                        self._log_event(
                            EventType.DELIVERY_FAILED,
                            sender_id=tx.sender_id,
                            receiver_id=tx.receiver_id,
                            message_id=tx.message_id,
                            attempt=tx.attempts,
                            status="FAILURE",
                            details=(
                                f"Delivery failed after reaching max_retries={self.max_retries}."
                            ),
                        )
        return triggered_timeouts

    def retransmit(
        self,
        sender_id: str,
        message_id: str,
        *,
        deliver_message: bool = True,
        deliver_ack: bool = True,
    ) -> bool:
        """Retransmit a timed-out message if retry budget remains."""
        sender = self.get_sender(sender_id)
        self._validate_non_empty_id(message_id, "message_id")

        tx = self._transactions.get((sender_id, message_id))
        if tx is None:
            reason = (
                f"Invalid sequence: cannot retransmit unsent message {message_id!r}."
            )
            self._log_event(
                EventType.PROTOCOL_ERROR,
                sender_id=sender_id,
                message_id=message_id,
                status="FAILURE",
                details=reason,
            )
            self._invalid_sequences.append(
                {
                    "sender_id": sender_id,
                    "message_id": message_id,
                    "step": self._step_counter,
                    "reason": reason,
                }
            )
            return False

        if tx.acknowledged:
            reason = (
                f"Invalid sequence: message {message_id!r} is already acknowledged."
            )
            self._log_event(
                EventType.PROTOCOL_ERROR,
                sender_id=sender_id,
                receiver_id=tx.receiver_id,
                message_id=message_id,
                status="FAILURE",
                details=reason,
            )
            self._invalid_sequences.append(
                {
                    "sender_id": sender_id,
                    "receiver_id": tx.receiver_id,
                    "message_id": message_id,
                    "step": self._step_counter,
                    "reason": reason,
                }
            )
            return False

        if tx.failed or tx.retries >= self.max_retries:
            if not tx.failed:
                tx.failed = True
                sender.mark_failed(message_id)
                self._log_event(
                    EventType.DELIVERY_FAILED,
                    sender_id=sender_id,
                    receiver_id=tx.receiver_id,
                    message_id=message_id,
                    attempt=tx.attempts,
                    status="FAILURE",
                    details=(
                        f"Maximum retry limit ({self.max_retries}) exceeded."
                    ),
                )
            else:
                self._log_event(
                    EventType.PROTOCOL_ERROR,
                    sender_id=sender_id,
                    receiver_id=tx.receiver_id,
                    message_id=message_id,
                    attempt=tx.attempts,
                    status="FAILURE",
                    details=(
                        f"Retransmission rejected: maximum retry limit "
                        f"({self.max_retries}) already reached."
                    ),
                )
            return False

        if not tx.timed_out:
            reason = (
                f"Invalid sequence: message {message_id!r} has not timed out."
            )
            self._log_event(
                EventType.PROTOCOL_ERROR,
                sender_id=sender_id,
                receiver_id=tx.receiver_id,
                message_id=message_id,
                status="FAILURE",
                details=reason,
            )
            self._invalid_sequences.append(
                {
                    "sender_id": sender_id,
                    "receiver_id": tx.receiver_id,
                    "message_id": message_id,
                    "step": self._step_counter,
                    "reason": reason,
                }
            )
            return False

        tx.retries += 1
        tx.attempts += 1
        tx.ticks_waiting = 0
        tx.timed_out = False

        self._log_event(
            EventType.RETRANSMISSION,
            sender_id=sender_id,
            receiver_id=tx.receiver_id,
            message_id=message_id,
            attempt=tx.attempts,
            status="INFO",
            details=f"Retransmission attempt {tx.retries} of {self.max_retries}.",
        )

        receiver = self.get_receiver(tx.receiver_id)
        self._deliver_to_receiver(
            tx=tx,
            sender=sender,
            receiver=receiver,
            deliver_message=deliver_message,
            deliver_ack=deliver_ack,
        )
        return True

    def get_transaction(
        self, sender_id: str, message_id: str
    ) -> MessageTransaction:
        """Retrieve the tracked MessageTransaction for ``(sender_id, message_id)``."""
        key = (sender_id, message_id)
        if key not in self._transactions:
            raise ProtocolError(
                f"No transaction found for sender {sender_id!r} and message {message_id!r}."
            )
        return self._transactions[key]

    def get_event_log(self) -> List[ProtocolEvent]:
        """Return a copy of the ordered simulation event log."""
        return list(self._events)

    def verify(self) -> Dict[str, Any]:
        """Return structured verification results for the simulated protocol run."""
        completed = [
            (tx.sender_id, tx.receiver_id, tx.message_id)
            for tx in self._transactions.values()
            if tx.acknowledged
        ]
        failed = [
            (tx.sender_id, tx.receiver_id, tx.message_id)
            for tx in self._transactions.values()
            if tx.failed
        ]
        pending = [
            (tx.sender_id, tx.receiver_id, tx.message_id)
            for tx in self._transactions.values()
            if not tx.acknowledged and not tx.failed
        ]
        timeout_events = [
            e for e in self._events if e.event_type == EventType.TIMEOUT
        ]
        retransmission_events = [
            e for e in self._events if e.event_type == EventType.RETRANSMISSION
        ]

        valid_communication = (
            len(self._invalid_sequences) == 0
            and len(self._auth_violations) == 0
            and len(failed) == 0
        )
        successful_completion = (
            valid_communication and len(completed) > 0 and len(pending) == 0
        )

        return {
            "protocol_name": self.name,
            "valid_communication": valid_communication,
            "successful_completion": successful_completion,
            "invalid_sequences": list(self._invalid_sequences),
            "authentication_violations": list(self._auth_violations),
            "authentication_failures": list(self._auth_failures),
            "timeout_events": timeout_events,
            "retransmission_attempts": retransmission_events,
            "completed_communications": completed,
            "failed_communications": failed,
            "pending_communications": pending,
            "total_events": len(self._events),
        }


class Protocol:
    def __init__(self, participants: List[DFA], name: str = "Protocol"):
        self.participants = participants
        self.name = name
        self.system = product(participants, name=f"{name}-system")

    @classmethod
    def from_dict(cls, data: dict) -> "Protocol":
        return cls(
            [DFA.from_dict(p) for p in data["participants"]],
            data.get("name", "Protocol"),
        )

    def analyze(self) -> Dict:
        reach = reachable_states(self.system)
        deadlocks = find_deadlocks(self.system)
        return {
            "name": self.name,
            "participants": [p.name for p in self.participants],
            "reachable_states": len(reach),
            "deadlock_free": not deadlocks,
            "deadlocks": [
                {"state": list(d["state"]), "trace": d["trace"]} for d in deadlocks
            ],
        }
