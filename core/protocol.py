"""High-level protocol model: a set of communicating participants."""
from __future__ import annotations
from typing import Dict, List

from .dfa import DFA
from .product_automata import product
from .reachability import reachable_states
from .deadlock import find_deadlocks


class Protocol:
    def __init__(self, participants: List[DFA], name: str = "Protocol"):
        self.participants = participants
        self.name = name
        self.system = product(participants, name=f"{name}-system")

    @classmethod
    def from_dict(cls, data: dict) -> "Protocol":
        return cls([DFA.from_dict(p) for p in data["participants"]], data.get("name", "Protocol"))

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
