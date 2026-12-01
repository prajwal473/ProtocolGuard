"""Deterministic Finite Automaton (DFA) engine for ProtocolGuard.

Implements the formal model DFA = (Q, Sigma, delta, q0, F) with support for
partial transition functions, structural and determinism validation, input
execution, and transition table inspection.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Dict, Hashable, Optional, Set, Tuple

State = Hashable
Symbol = Hashable


class DFAError(ValueError):
    """Base exception for DFA construction, validation, and execution errors."""


class DFAValidationError(DFAError):
    """Raised when a DFA violates formal structural or determinism rules."""


class InvalidSymbolError(DFAError):
    """Raised when an input or transition symbol does not belong to Sigma."""


class UndefinedTransitionError(DFAError, KeyError):
    """Raised when a requested transition (state, symbol) is undefined."""

    def __str__(self) -> str:
        return ValueError.__str__(self)


def _is_hashable(value: Any) -> bool:
    """Return True if value is hashable, otherwise False."""
    try:
        hash(value)
    except TypeError:
        return False
    return True


def _ensure_deterministic_target(
    src: Any,
    sym: Any,
    dst: Any,
    states: Set[State],
) -> None:
    """Reject non-deterministic or unhashable transition targets."""
    if isinstance(dst, (set, list)) or (
        isinstance(dst, frozenset) and dst not in states
    ):
        raise DFAValidationError(
            f"Non-deterministic transition from {src!r} on symbol {sym!r}: "
            f"target {dst!r} must be a single state."
        )
    if not _is_hashable(dst):
        raise DFAValidationError(
            f"Invalid transition target {dst!r} from {src!r} on {sym!r}: "
            "states must be hashable."
        )


def _normalize_transitions(
    transitions: Any,
    states: Set[State],
) -> Dict[Tuple[State, Symbol], State]:
    """Normalize flat, nested, or edge-list transitions into {(src, sym): dst}."""
    if transitions is None:
        raise DFAValidationError("Transitions must not be None.")

    normalized: Dict[Tuple[State, Symbol], State] = {}

    if isinstance(transitions, Mapping):
        if not transitions:
            return normalized

        has_nested = any(isinstance(v, Mapping) for v in transitions.values())
        if has_nested:
            for src, outgoing in transitions.items():
                if not isinstance(outgoing, Mapping):
                    raise DFAValidationError(
                        f"Inconsistent nested transition entry for state {src!r}: "
                        "expected a mapping of symbol -> next_state."
                    )
                if not _is_hashable(src):
                    raise DFAValidationError(
                        f"Transition source state {src!r} must be hashable."
                    )
                for sym, dst in outgoing.items():
                    if not _is_hashable(sym):
                        raise DFAValidationError(
                            f"Transition symbol {sym!r} must be hashable."
                        )
                    _ensure_deterministic_target(src, sym, dst, states)
                    normalized[(src, sym)] = dst
            return normalized

        for key, dst in transitions.items():
            if not isinstance(key, tuple) or len(key) != 2:
                raise DFAValidationError(
                    f"Invalid transition key {key!r}; expected (state, symbol)."
                )
            src, sym = key
            if not _is_hashable(src):
                raise DFAValidationError(
                    f"Transition source state {src!r} must be hashable."
                )
            if not _is_hashable(sym):
                raise DFAValidationError(
                    f"Transition symbol {sym!r} must be hashable."
                )
            _ensure_deterministic_target(src, sym, dst, states)
            normalized[(src, sym)] = dst
        return normalized

    if isinstance(transitions, Iterable) and not isinstance(
        transitions, (str, bytes, bytearray)
    ):
        for entry in transitions:
            if (
                not isinstance(entry, (tuple, list))
                or len(entry) != 3
            ):
                raise DFAValidationError(
                    f"Invalid transition entry {entry!r}; "
                    "expected (source, symbol, destination)."
                )
            src, sym, dst = entry
            if not _is_hashable(src):
                raise DFAValidationError(
                    f"Transition source state {src!r} must be hashable."
                )
            if not _is_hashable(sym):
                raise DFAValidationError(
                    f"Transition symbol {sym!r} must be hashable."
                )
            _ensure_deterministic_target(src, sym, dst, states)
            key = (src, sym)
            if key in normalized:
                raise DFAValidationError(
                    f"Non-deterministic transition: multiple transitions defined "
                    f"for state {src!r} on symbol {sym!r}."
                )
            normalized[key] = dst
        return normalized

    raise DFAValidationError(
        f"Unsupported transitions type {type(transitions).__name__!r}."
    )


def _materialize_hashable_set(items: Any, field_name: str) -> Set[Any]:
    """Convert an iterable into a set while validating type and hashability."""
    if items is None:
        raise DFAValidationError(f"{field_name} must not be None.")
    if not isinstance(items, Iterable):
        raise DFAValidationError(f"{field_name} must be an iterable.")
    try:
        return set(items)
    except TypeError as exc:
        raise DFAValidationError(
            f"All elements in {field_name} must be hashable."
        ) from exc


class DFA:
    """Deterministic Finite Automaton: DFA = (Q, Sigma, delta, q0, F).

    Supports partial transition functions where some (state, symbol) pairs may
    be undefined. Missing transitions are never synthesized automatically.
    """

    def __init__(
        self,
        states: Iterable[State],
        alphabet: Iterable[Symbol],
        transitions: Any,
        initial_state: State,
        accepting_states: Optional[Iterable[State]] = None,
        name: Optional[str] = "DFA",
    ) -> None:
        """Initialize and validate a Deterministic Finite Automaton.

        Args:
            states: Finite set Q of states (hashable values).
            alphabet: Finite set Sigma of valid input symbols.
            transitions: Transition function delta as {(q, a): q'},
                {q: {a: q'}}, or an iterable of (q, a, q') triples.
            initial_state: Start state q0 in Q.
            accepting_states: Set F of accepting states (subset of Q).
                Defaults to an empty set if omitted or None.
            name: Optional human-readable identifier for this automaton.
        """
        self.states: Set[State] = _materialize_hashable_set(states, "states")
        self.alphabet: Set[Symbol] = _materialize_hashable_set(alphabet, "alphabet")
        self.initial_state: State = initial_state
        self.accepting_states: Set[State] = (
            set()
            if accepting_states is None
            else _materialize_hashable_set(accepting_states, "accepting_states")
        )
        self.name: Optional[str] = name
        self.transitions: Dict[Tuple[State, Symbol], State] = _normalize_transitions(
            transitions, self.states
        )
        self.validate()

    @property
    def start(self) -> State:
        """Alias for initial_state for downstream module compatibility."""
        return self.initial_state

    @property
    def accepting(self) -> Set[State]:
        """Alias for accepting_states for downstream module compatibility."""
        return self.accepting_states

    def validate(self) -> None:
        """Validate structural integrity and determinism of the DFA.

        Checks that:
            - initial_state belongs to states (Q).
            - accepting_states (F) is a subset of states (Q).
            - All transition source and destination states exist in Q.
            - All transition symbols belong to alphabet (Sigma).
            - All transitions are deterministic (single target per (state, symbol)).

        Raises:
            DFAValidationError: If any validation constraint fails.
        """
        if not _is_hashable(self.initial_state):
            raise DFAValidationError(
                f"Initial state {self.initial_state!r} must be hashable."
            )
        if self.initial_state not in self.states:
            raise DFAValidationError(
                f"Initial state {self.initial_state!r} does not exist in states."
            )

        invalid_accepting = self.accepting_states - self.states
        if invalid_accepting:
            raise DFAValidationError(
                f"Accepting states {invalid_accepting!r} do not exist in states."
            )

        if not isinstance(self.transitions, Mapping):
            raise DFAValidationError("Transitions must be a mapping.")

        for key, dst in self.transitions.items():
            if not isinstance(key, tuple) or len(key) != 2:
                raise DFAValidationError(
                    f"Invalid transition key {key!r}; expected (state, symbol)."
                )
            src, sym = key
            if not _is_hashable(src) or src not in self.states:
                raise DFAValidationError(
                    f"Transition source state {src!r} does not exist in states."
                )
            if not _is_hashable(sym) or sym not in self.alphabet:
                raise InvalidSymbolError(
                    f"Transition symbol {sym!r} does not belong to alphabet."
                )
            _ensure_deterministic_target(src, sym, dst, self.states)
            if dst not in self.states:
                raise DFAValidationError(
                    f"Transition destination state {dst!r} does not exist in states."
                )

    def transition(self, current_state: State, symbol: Symbol) -> State:
        """Return the next state for (current_state, symbol).

        Args:
            current_state: Active state in Q.
            symbol: Input symbol in Sigma.

        Returns:
            The unique destination state delta(current_state, symbol).

        Raises:
            DFAValidationError: If current_state is not in Q.
            InvalidSymbolError: If symbol is not in Sigma.
            UndefinedTransitionError: If no transition is defined for
                (current_state, symbol).
        """
        if not _is_hashable(current_state) or current_state not in self.states:
            raise DFAValidationError(
                f"State {current_state!r} does not exist in states."
            )
        if not _is_hashable(symbol) or symbol not in self.alphabet:
            raise InvalidSymbolError(
                f"Symbol {symbol!r} does not belong to alphabet."
            )
        key = (current_state, symbol)
        if key not in self.transitions:
            raise UndefinedTransitionError(
                f"No transition defined from state {current_state!r} "
                f"on symbol {symbol!r}."
            )
        return self.transitions[key]

    def step(self, state: State, symbol: Symbol) -> Optional[State]:
        """Return the next state if defined, or None for partial missing moves."""
        return self.transitions.get((state, symbol))

    def run(self, input_sequence: Iterable[Symbol]) -> bool:
        """Process an entire input sequence from q0 and return acceptance.

        Validates every symbol in the sequence against Sigma. In a partial DFA,
        encountering an undefined transition causes the sequence to be rejected
        (returns False), while still validating remaining symbols in the sequence.

        Args:
            input_sequence: Iterable of input symbols from Sigma.

        Returns:
            True if all transitions succeed and the final state is in F,
            otherwise False.

        Raises:
            TypeError: If input_sequence is None or not iterable.
            InvalidSymbolError: If any symbol is not in Sigma.
        """
        if input_sequence is None or not isinstance(input_sequence, Iterable):
            raise TypeError("input_sequence must be an iterable of symbols.")

        current: Optional[State] = self.initial_state
        for symbol in input_sequence:
            if not _is_hashable(symbol) or symbol not in self.alphabet:
                raise InvalidSymbolError(
                    f"Input symbol {symbol!r} does not belong to alphabet."
                )
            if current is not None:
                current = self.transitions.get((current, symbol))

        return current is not None and current in self.accepting_states

    def accepts(self, input_sequence: Iterable[Symbol]) -> bool:
        """Return True if input_sequence finishes in an accepting state."""
        return self.run(input_sequence)

    def get_enabled_transitions(self, current_state: State) -> Dict[Symbol, State]:
        """Return all valid outgoing transitions from current_state.

        Args:
            current_state: State in Q whose outgoing transitions to inspect.

        Returns:
            Dictionary mapping each enabled symbol to its destination state.

        Raises:
            DFAValidationError: If current_state does not exist in Q.
        """
        if not _is_hashable(current_state) or current_state not in self.states:
            raise DFAValidationError(
                f"State {current_state!r} does not exist in states."
            )
        return {
            sym: dst
            for (src, sym), dst in self.transitions.items()
            if src == current_state
        }

    def enabled(self, state: State) -> Set[Symbol]:
        """Return the set of enabled symbols from state."""
        return set(self.get_enabled_transitions(state).keys())

    def get_transition_table(self) -> Dict[State, Dict[Symbol, State]]:
        """Return the transition table as {state: {symbol: next_state}}."""
        table: Dict[State, Dict[Symbol, State]] = {state: {} for state in self.states}
        for (src, sym), dst in self.transitions.items():
            table[src][sym] = dst
        return table

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DFA":
        """Construct a DFA from a serialized dictionary representation."""
        initial_state = (
            data["initial_state"] if "initial_state" in data else data["start"]
        )
        accepting_states = data.get("accepting_states", data.get("accepting", []))
        raw_transitions = data["transitions"]
        if isinstance(raw_transitions, list):
            transitions: Any = [
                (t["from"], t["symbol"], t["to"]) for t in raw_transitions
            ]
        else:
            transitions = raw_transitions
        return cls(
            states=data["states"],
            alphabet=data["alphabet"],
            transitions=transitions,
            initial_state=initial_state,
            accepting_states=accepting_states,
            name=data.get("name", "DFA"),
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, DFA):
            return NotImplemented
        return (
            self.states == other.states
            and self.alphabet == other.alphabet
            and self.transitions == other.transitions
            and self.initial_state == other.initial_state
            and self.accepting_states == other.accepting_states
            and self.name == other.name
        )

    def __repr__(self) -> str:
        return (
            f"DFA(name={self.name!r}, states={self.states!r}, "
            f"alphabet={self.alphabet!r}, initial_state={self.initial_state!r}, "
            f"accepting_states={self.accepting_states!r})"
        )
