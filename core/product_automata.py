"""Product automata for ProtocolGuard.

Provides:
- ``ProductAutomaton``: On-the-fly asynchronous interleaving product of DFAs,
  where global states are immutable tuples ``(q1, q2, ..., qn)`` and each
  transition advances exactly one participating DFA.
- ``product``: Existing synchronous product builder preserved for
  compatibility with existing verification modules.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import NamedTuple, Optional, Sequence, Set, Tuple

from .dfa import DFA, State, Symbol

GlobalState = Tuple[State, ...]


class ProductAutomatonError(ValueError):
    """Base exception for ProductAutomaton construction and transition errors."""


class InvalidParticipantError(ProductAutomatonError, IndexError):
    """Raised when a participant index is out of bounds or invalid."""

    def __str__(self) -> str:
        return ValueError.__str__(self)


class InvalidGlobalStateError(ProductAutomatonError):
    """Raised when a global state does not match the product state space."""


class ProductTransition(NamedTuple):
    """Represents a single asynchronous transition in a product automaton."""

    participant_index: int
    symbol: Symbol
    next_state: GlobalState


class ProductAutomaton:
    """Asynchronous interleaving product of multiple DFAs.

    Given DFAs M_1, M_2, ..., M_n, global states are immutable tuples
    ``(q_1, q_2, ..., q_n)`` with ``q_i in Q_i``. Each transition selects one
    participating DFA ``i`` and an enabled symbol ``a in Sigma_i``, advancing
    only ``q_i`` to ``delta_i(q_i, a)`` while all other components stay fixed.
    """

    def __init__(
        self,
        automata: Sequence[DFA],
        name: Optional[str] = "ProductAutomaton",
    ) -> None:
        """Initialize an asynchronous product automaton.

        Args:
            automata: Non-empty sequence of DFA instances.
            name: Optional human-readable identifier for the product automaton.

        Raises:
            ProductAutomatonError: If ``automata`` is None, not iterable, or empty.
            TypeError: If any item in ``automata`` is not a ``DFA`` instance.
        """
        if automata is None or not isinstance(automata, Iterable):
            raise ProductAutomatonError("automata must be a non-empty sequence of DFAs.")

        participants = tuple(automata)
        if not participants:
            raise ProductAutomatonError(
                "Cannot construct ProductAutomaton from an empty automata sequence."
            )

        for idx, automaton in enumerate(participants):
            if not isinstance(automaton, DFA):
                raise TypeError(
                    f"Participant at index {idx} is {type(automaton).__name__!r}, "
                    "expected DFA."
                )
            automaton.validate()

        self.automata: Tuple[DFA, ...] = participants
        self.name: Optional[str] = name

    @property
    def num_participants(self) -> int:
        """Return the number of participating DFAs."""
        return len(self.automata)

    @property
    def alphabet(self) -> Set[Symbol]:
        """Return the union of all participants' alphabets."""
        return set().union(*(automaton.alphabet for automaton in self.automata))

    def initial_state(self) -> GlobalState:
        """Return the combined initial global state ``(q0_1, ..., q0_n)``."""
        return tuple(automaton.initial_state for automaton in self.automata)

    def _validate_global_state(self, global_state: GlobalState) -> None:
        """Validate that ``global_state`` is a well-formed global state tuple."""
        if not isinstance(global_state, tuple):
            raise InvalidGlobalStateError(
                f"Global state must be an immutable tuple, got "
                f"{type(global_state).__name__!r}."
            )
        if len(global_state) != len(self.automata):
            raise InvalidGlobalStateError(
                f"Global state length {len(global_state)} does not match "
                f"number of participants ({len(self.automata)})."
            )
        for idx, (local_state, automaton) in enumerate(
            zip(global_state, self.automata)
        ):
            try:
                is_valid = local_state in automaton.states
            except TypeError as exc:
                raise InvalidGlobalStateError(
                    f"Component state at index {idx} ({local_state!r}) is unhashable."
                ) from exc
            if not is_valid:
                raise InvalidGlobalStateError(
                    f"Component state {local_state!r} at participant index {idx} "
                    f"does not belong to participant {automaton.name!r} states."
                )

    def _validate_participant_index(self, participant_index: int) -> None:
        """Validate that ``participant_index`` is a valid 0-based participant index."""
        if isinstance(participant_index, bool) or not isinstance(
            participant_index, int
        ):
            raise InvalidParticipantError(
                f"Participant index must be an integer, got "
                f"{type(participant_index).__name__!r}."
            )
        if participant_index < 0 or participant_index >= len(self.automata):
            raise InvalidParticipantError(
                f"Participant index {participant_index} is out of bounds for "
                f"{len(self.automata)} participants."
            )

    def get_enabled_transitions(
        self, global_state: GlobalState
    ) -> list[ProductTransition]:
        """Return all valid asynchronous transitions from ``global_state``.

        Each returned ``ProductTransition`` identifies the participating
        automaton index, the input symbol, and the resulting global state
        tuple where only that participant changed state.

        Args:
            global_state: Current global state tuple ``(q_1, ..., q_n)``.

        Returns:
            List of ``ProductTransition(participant_index, symbol, next_state)``.

        Raises:
            InvalidGlobalStateError: If ``global_state`` is malformed or contains
                an unknown component state.
        """
        self._validate_global_state(global_state)

        enabled: list[ProductTransition] = []
        for idx, automaton in enumerate(self.automata):
            outgoing = automaton.get_enabled_transitions(global_state[idx])
            for symbol, next_local_state in outgoing.items():
                next_global = (
                    global_state[:idx]
                    + (next_local_state,)
                    + global_state[idx + 1 :]
                )
                enabled.append(
                    ProductTransition(
                        participant_index=idx,
                        symbol=symbol,
                        next_state=next_global,
                    )
                )
        return enabled

    def transition(
        self,
        global_state: GlobalState,
        participant_index: int,
        symbol: Symbol,
    ) -> GlobalState:
        """Execute an asynchronous transition for one participant.

        Only the participant at ``participant_index`` transitions on
        ``symbol``; all other participants retain their current states.

        Args:
            global_state: Current global state tuple ``(q_1, ..., q_n)``.
            participant_index: Zero-based index of the active participant.
            symbol: Input symbol in that participant's alphabet.

        Returns:
            New immutable global state tuple after the transition.

        Raises:
            InvalidGlobalStateError: If ``global_state`` is invalid.
            InvalidParticipantError: If ``participant_index`` is invalid or
                out of range.
            InvalidSymbolError: If ``symbol`` is not in the participant's alphabet.
            UndefinedTransitionError: If the participant has no defined
                transition for ``(global_state[participant_index], symbol)``.
        """
        self._validate_global_state(global_state)
        self._validate_participant_index(participant_index)

        next_local_state = self.automata[participant_index].transition(
            global_state[participant_index], symbol
        )
        return (
            global_state[:participant_index]
            + (next_local_state,)
            + global_state[participant_index + 1 :]
        )

    def is_accepting(self, global_state: GlobalState) -> bool:
        """Return True iff every participant in ``global_state`` is accepting."""
        self._validate_global_state(global_state)
        return all(
            local_state in automaton.accepting_states
            for local_state, automaton in zip(global_state, self.automata)
        )

    def __repr__(self) -> str:
        participant_names = [a.name for a in self.automata]
        return (
            f"ProductAutomaton(name={self.name!r}, "
            f"participants={participant_names!r})"
        )


def product(automata: Sequence[DFA], name: str = "Product") -> DFA:
    if not automata:
        raise ValueError("Need at least one automaton")

    alphabet = set().union(*(a.alphabet for a in automata))
    transitions = {}
    start = tuple(a.start for a in automata)
    states = {start}
    stack = [start]

    while stack:
        current: Tuple = stack.pop()
        for sym in alphabet:
            owners = [i for i, a in enumerate(automata) if sym in a.alphabet]
            nxt = list(current)
            ok = True
            for i in owners:
                dst = automata[i].step(current[i], sym)
                if dst is None:
                    ok = False
                    break
                nxt[i] = dst
            if not ok:
                continue
            nxt_t = tuple(nxt)
            transitions[(current, sym)] = nxt_t
            if nxt_t not in states:
                states.add(nxt_t)
                stack.append(nxt_t)

    accepting = {
        s
        for s in states
        if all(s[i] in automata[i].accepting for i in range(len(automata)))
    }
    return DFA(states, alphabet, transitions, start, accepting, name=name)
