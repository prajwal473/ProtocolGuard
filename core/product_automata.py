"""Synchronous product of DFAs.

Symbols shared by several automata must be taken by all of them together;
symbols private to one automaton are taken independently (interleaving).
"""
from __future__ import annotations
from typing import Sequence, Tuple

from .dfa import DFA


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
        s for s in states if all(s[i] in automata[i].accepting for i in range(len(automata)))
    }
    return DFA(states, alphabet, transitions, start, accepting, name=name)
