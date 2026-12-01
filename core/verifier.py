"""Unified verification layer integrating all ProtocolGuard core engines.

Connects:
- ``core.dfa.DFA``
- ``core.product_automata.ProductAutomaton``
- ``core.reachability.ReachabilityAnalyzer``
- ``core.deadlock.DeadlockDetector``
- ``core.protocol.CommunicationProtocol``

into a single ``ProtocolVerifier`` workflow producing a structured
``VerificationReport``.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .deadlock import DeadlockDetector, DeadlockError
from .dfa import DFA, DFAError
from .product_automata import (
    GlobalState,
    ProductAutomaton,
    ProductAutomatonError,
    ProductTransition,
)
from .protocol import CommunicationProtocol, ProtocolError, ProtocolEvent
from .reachability import ReachabilityAnalyzer, ReachabilityError


class VerifierError(ValueError):
    """Raised when verifier configuration or verification execution fails."""


@dataclass(frozen=True)
class VerificationReport:
    """Structured report combining formal automata and protocol simulation results."""

    name: str
    verification_status: str
    passed: bool
    num_participants: int
    participant_names: Tuple[Optional[str], ...]
    initial_state: GlobalState
    total_possible_states: int
    total_reachable_states: int
    total_unreachable_states: int
    reachable_states: Set[GlobalState]
    unreachable_states: Set[GlobalState]
    deadlock_states: List[GlobalState]
    deadlock_details: List[Dict[str, Any]]
    deadlock_free: bool
    simulation_included: bool
    communication_valid: Optional[bool]
    communication_completed: Optional[bool]
    authentication_violations: List[Dict[str, Any]]
    invalid_sequences: List[Dict[str, Any]]
    timeout_events: List[ProtocolEvent]
    retransmission_attempts: List[ProtocolEvent]
    failed_communications: List[Tuple[str, str, str]]
    pending_communications: List[Tuple[str, str, str]]
    total_communication_events: int

    def to_dict(self) -> Dict[str, Any]:
        """Serialize the verification report into a plain dictionary."""
        return {
            "name": self.name,
            "verification_status": self.verification_status,
            "passed": self.passed,
            "num_participants": self.num_participants,
            "participant_names": list(self.participant_names),
            "initial_state": self.initial_state,
            "total_possible_states": self.total_possible_states,
            "total_reachable_states": self.total_reachable_states,
            "total_unreachable_states": self.total_unreachable_states,
            "reachable_states": set(self.reachable_states),
            "unreachable_states": set(self.unreachable_states),
            "deadlock_states": list(self.deadlock_states),
            "deadlock_details": list(self.deadlock_details),
            "deadlock_free": self.deadlock_free,
            "simulation_included": self.simulation_included,
            "communication_valid": self.communication_valid,
            "communication_completed": self.communication_completed,
            "authentication_violations": list(self.authentication_violations),
            "invalid_sequences": list(self.invalid_sequences),
            "timeout_events": list(self.timeout_events),
            "retransmission_attempts": list(self.retransmission_attempts),
            "failed_communications": list(self.failed_communications),
            "pending_communications": list(self.pending_communications),
            "total_communication_events": self.total_communication_events,
        }


class ProtocolVerifier:
    """Unified verification workflow for ProtocolGuard.

    Composes participant DFAs into an asynchronous ``ProductAutomaton``,
    runs BFS reachability analysis and deadlock detection, and optionally
    integrates verification results from a ``CommunicationProtocol`` run.
    """

    def __init__(
        self,
        participants: Sequence[DFA],
        communication_protocol: Optional[CommunicationProtocol] = None,
        name: str = "ProtocolVerification",
    ) -> None:
        """Initialize the unified protocol verifier.

        Args:
            participants: Non-empty sequence of participant ``DFA`` instances.
            communication_protocol: Optional ``CommunicationProtocol`` instance
                whose simulation results are integrated during verification.
            name: Human-readable verification run identifier.

        Raises:
            VerifierError: If ``participants``, ``communication_protocol``, or
                ``name`` is invalid.
        """
        if not isinstance(name, str) or not name.strip():
            raise VerifierError("name must be a non-empty string.")
        if participants is None or not isinstance(participants, Iterable):
            raise VerifierError("participants must be a non-empty sequence of DFAs.")

        participant_tuple = tuple(participants)
        if not participant_tuple:
            raise VerifierError(
                "At least one participant DFA is required for verification."
            )

        for idx, participant in enumerate(participant_tuple):
            if not isinstance(participant, DFA):
                raise VerifierError(
                    f"Participant at index {idx} has type "
                    f"{type(participant).__name__!r}; expected DFA."
                )

        if communication_protocol is not None and not isinstance(
            communication_protocol, CommunicationProtocol
        ):
            raise VerifierError(
                "communication_protocol must be an instance of "
                "CommunicationProtocol or None."
            )

        self.name: str = name
        self.participants: Tuple[DFA, ...] = participant_tuple
        self.communication_protocol: Optional[CommunicationProtocol] = (
            communication_protocol
        )

        try:
            self.product_automaton: ProductAutomaton = ProductAutomaton(
                self.participants, name=f"{name}-Product"
            )
            self.reachability_analyzer: ReachabilityAnalyzer = ReachabilityAnalyzer(
                self.product_automaton
            )
            self.deadlock_detector: DeadlockDetector = DeadlockDetector(
                self.product_automaton, self.reachability_analyzer
            )
        except (
            DFAError,
            ProductAutomatonError,
            ReachabilityError,
            DeadlockError,
            TypeError,
        ) as exc:
            raise VerifierError(f"Invalid verification configuration: {exc}") from exc

    def get_transition_graph(self) -> Dict[GlobalState, List[ProductTransition]]:
        """Return the explored reachable state-transition graph."""
        return self.reachability_analyzer.get_transition_graph()

    def get_shortest_path(
        self, target_state: GlobalState
    ) -> Optional[List[ProductTransition]]:
        """Return the shortest transition path to ``target_state``, or None."""
        try:
            return self.reachability_analyzer.get_shortest_path(target_state)
        except (ProductAutomatonError, ReachabilityError) as exc:
            raise VerifierError(str(exc)) from exc

    @staticmethod
    def _compute_status(
        deadlock_free: bool,
        simulation_included: bool,
        communication_ok: bool,
    ) -> Tuple[bool, str]:
        """Compute overall pass flag and verification status string."""
        if not simulation_included:
            if deadlock_free:
                return True, "VERIFIED"
            return False, "FAILED_DEADLOCK"

        if deadlock_free and communication_ok:
            return True, "VERIFIED"
        if not deadlock_free and not communication_ok:
            return False, "FAILED_DEADLOCK_AND_COMMUNICATION"
        if not deadlock_free:
            return False, "FAILED_DEADLOCK"
        return False, "FAILED_COMMUNICATION"

    def verify(
        self,
        communication_protocol: Optional[CommunicationProtocol] = None,
    ) -> VerificationReport:
        """Execute full automata verification and optional simulation integration.

        Args:
            communication_protocol: Optional ``CommunicationProtocol`` override
                for this verification call. Falls back to the instance provided
                at initialization if omitted.

        Returns:
            ``VerificationReport`` summarizing automata reachability, deadlock
            detection, and (if provided) communication simulation findings.

        Raises:
            VerifierError: If an invalid ``communication_protocol`` is supplied
                or an underlying verification engine fails.
        """
        active_protocol = (
            self.communication_protocol
            if communication_protocol is None
            else communication_protocol
        )
        if active_protocol is not None and not isinstance(
            active_protocol, CommunicationProtocol
        ):
            raise VerifierError(
                "communication_protocol must be an instance of "
                "CommunicationProtocol or None."
            )

        try:
            reach_result = self.reachability_analyzer.analyze()
            deadlock_report = self.deadlock_detector.get_deadlock_report()
        except (
            DFAError,
            ProductAutomatonError,
            ReachabilityError,
            DeadlockError,
        ) as exc:
            raise VerifierError(f"Automata verification failed: {exc}") from exc

        deadlock_free: bool = bool(deadlock_report["deadlock_free"])

        if active_protocol is not None:
            try:
                sim_result = active_protocol.verify()
            except ProtocolError as exc:
                raise VerifierError(
                    f"Communication simulation verification failed: {exc}"
                ) from exc

            simulation_included = True
            comm_valid = bool(sim_result["valid_communication"])
            comm_completed = bool(sim_result["successful_completion"])
            pending_comms = list(sim_result["pending_communications"])
            comm_ok = comm_valid and len(pending_comms) == 0
            auth_violations = list(sim_result["authentication_violations"])
            invalid_sequences = list(sim_result["invalid_sequences"])
            timeout_events = list(sim_result["timeout_events"])
            retransmission_attempts = list(sim_result["retransmission_attempts"])
            failed_comms = list(sim_result["failed_communications"])
            total_comm_events = int(sim_result["total_events"])
        else:
            simulation_included = False
            comm_valid = None
            comm_completed = None
            pending_comms = []
            comm_ok = True
            auth_violations = []
            invalid_sequences = []
            timeout_events = []
            retransmission_attempts = []
            failed_comms = []
            total_comm_events = 0

        passed, status = self._compute_status(
            deadlock_free=deadlock_free,
            simulation_included=simulation_included,
            communication_ok=comm_ok,
        )

        return VerificationReport(
            name=self.name,
            verification_status=status,
            passed=passed,
            num_participants=self.product_automaton.num_participants,
            participant_names=tuple(p.name for p in self.participants),
            initial_state=reach_result["initial_state"],
            total_possible_states=reach_result["total_possible_states"],
            total_reachable_states=reach_result["total_reachable_states"],
            total_unreachable_states=reach_result["total_unreachable_states"],
            reachable_states=reach_result["reachable_states"],
            unreachable_states=reach_result["unreachable_states"],
            deadlock_states=deadlock_report["deadlock_states"],
            deadlock_details=deadlock_report["deadlock_details"],
            deadlock_free=deadlock_free,
            simulation_included=simulation_included,
            communication_valid=comm_valid,
            communication_completed=comm_completed,
            authentication_violations=auth_violations,
            invalid_sequences=invalid_sequences,
            timeout_events=timeout_events,
            retransmission_attempts=retransmission_attempts,
            failed_communications=failed_comms,
            pending_communications=pending_comms,
            total_communication_events=total_comm_events,
        )
