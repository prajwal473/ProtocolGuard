"""Input parsing, validation, and JSON serialization helpers for Streamlit UI."""
from __future__ import annotations

from dataclasses import asdict, is_dataclass
from enum import Enum
import json
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from core.dfa import DFA
from core.product_automata import GlobalState
from core.verifier import VerificationReport


def parse_csv_items(raw_text: str) -> List[str]:
    """Parse comma- or newline-separated identifiers into an ordered unique list."""
    if not isinstance(raw_text, str):
        raise ValueError("Input must be text.")
    items: List[str] = []
    seen = set()
    for token in raw_text.replace("\n", ",").split(","):
        cleaned = token.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            items.append(cleaned)
    return items


def parse_transitions_text(raw_text: str) -> List[Tuple[str, str, str]]:
    """Parse transition lines in ``src, symbol -> dst`` or ``src, symbol, dst`` format."""
    if not isinstance(raw_text, str):
        raise ValueError("Transitions input must be text.")

    transitions: List[Tuple[str, str, str]] = []
    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if "->" in line:
            left, right = line.split("->", maxsplit=1)
            parts = [p.strip() for p in left.split(",")]
            dst = right.strip()
            if len(parts) != 2 or not parts[0] or not parts[1] or not dst:
                raise ValueError(
                    f"Line {line_no}: expected 'source, symbol -> destination', "
                    f"got {raw_line!r}."
                )
            transitions.append((parts[0], parts[1], dst))
        else:
            parts = [p.strip() for p in line.split(",")]
            if len(parts) != 3 or any(not p for p in parts):
                raise ValueError(
                    f"Line {line_no}: expected 'source, symbol -> destination' "
                    f"or 'source, symbol, destination', got {raw_line!r}."
                )
            transitions.append((parts[0], parts[1], parts[2]))

    return transitions


def format_transitions_text(dfa: DFA) -> str:
    """Format a DFA's transitions into ``src, symbol -> dst`` lines."""
    lines: List[str] = []
    for (src, sym), dst in sorted(
        dfa.transitions.items(), key=lambda item: (str(item[0][0]), str(item[0][1]))
    ):
        lines.append(f"{src}, {sym} -> {dst}")
    return "\n".join(lines)


def build_dfa_from_inputs(
    name: str,
    states_text: str,
    alphabet_text: str,
    initial_state: str,
    accepting_states: Iterable[str],
    transitions_text: str,
) -> DFA:
    """Validate form inputs and build a ``DFA`` instance."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Participant name must not be empty.")

    states = parse_csv_items(states_text)
    if not states:
        raise ValueError(f"Participant {name!r}: at least one state is required.")

    alphabet = parse_csv_items(alphabet_text)
    if not initial_state or not initial_state.strip():
        raise ValueError(f"Participant {name!r}: initial state must be selected.")

    transitions = parse_transitions_text(transitions_text)
    return DFA(
        states=states,
        alphabet=alphabet,
        transitions=transitions,
        initial_state=initial_state.strip(),
        accepting_states=list(accepting_states),
        name=name.strip(),
    )


def format_global_state(state: GlobalState) -> str:
    """Format an immutable global state tuple for readable UI display."""
    return "(" + ", ".join(str(part) for part in state) + ")"


def _to_json_compatible(value: Any) -> Any:
    """Recursively convert sets, tuples, enums, and dataclasses for JSON."""
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {k: _to_json_compatible(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): _to_json_compatible(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        if hasattr(value, "_fields"):
            return {
                field: _to_json_compatible(getattr(value, field))
                for field in value._fields
            }
        return [_to_json_compatible(item) for item in value]
    if isinstance(value, (set, frozenset)):
        items = [_to_json_compatible(item) for item in value]
        return sorted(items, key=lambda x: str(x))
    return value


def serialize_report_to_json(report: VerificationReport) -> str:
    """Serialize a ``VerificationReport`` into formatted JSON text."""
    payload = _to_json_compatible(report.to_dict())
    return json.dumps(payload, indent=2)


def build_participant_specs(participants: Sequence[DFA]) -> List[Dict[str, Any]]:
    """Convert DFA instances into editable UI dictionary specifications."""
    specs: List[Dict[str, Any]] = []
    for dfa in participants:
        specs.append(
            {
                "name": dfa.name or "Participant",
                "states_text": ", ".join(
                    sorted((str(s) for s in dfa.states), key=str)
                ),
                "alphabet_text": ", ".join(
                    sorted((str(sym) for sym in dfa.alphabet), key=str)
                ),
                "initial_state": str(dfa.initial_state),
                "accepting_states": sorted(str(s) for s in dfa.accepting_states),
                "transitions_text": format_transitions_text(dfa),
            }
        )
    return specs
