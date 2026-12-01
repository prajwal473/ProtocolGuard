"""Mock verification data - used until the real backend is connected.

Generates a protocol state machine that responds to the configuration so every
control in the UI has a visible effect. It builds the data by construction; it
is NOT a verifier. The real analysis lives in ``core/``.

Try these in the demo:
  * defaults (2 senders, 1 receiver)          -> WARNING (unreachable states)
  * 1 sender, 1 receiver, 1 retransmission     -> PASS
  * 2 senders, 2 receivers, auth on            -> FAIL (circular wait)
  * ACK on, max retransmissions = 0            -> FAIL (timeout dead end)
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List


def generate_mock_result(config: Dict[str, Any]) -> Dict[str, Any]:
    S = max(1, int(config.get("num_senders", 1)))
    R = max(1, int(config.get("num_receivers", 1)))
    auth = bool(config.get("require_auth", True))
    ack = bool(config.get("require_ack", True))
    T = float(config.get("timeout_seconds", 5.0))
    N = max(0, int(config.get("max_retransmissions", 0)))

    states: List[Dict[str, Any]] = []
    transitions: List[Dict[str, str]] = []
    paths: Dict[str, List[str]] = {}

    def add_state(sid: str, stype: str, desc: str, parent: str | None = None) -> None:
        paths[sid] = (paths[parent] + [sid]) if parent else [sid]
        states.append({"id": sid, "label": sid, "type": stype, "description": desc})

    def add_unreachable(sid: str, desc: str) -> None:
        states.append({"id": sid, "label": sid, "type": "intermediate", "description": desc})

    def link(src: str, dst: str, event: str, kind: str = "normal") -> None:
        transitions.append({"source": src, "target": dst, "event": event, "kind": kind})

    # ---- Core protocol DFA ------------------------------------------------
    add_state("IDLE", "initial", "Session not started")
    ready = "IDLE"
    if auth:
        add_state("AUTH_REQUESTED", "intermediate", "Credentials sent, awaiting verdict", "IDLE")
        add_state("AUTHENTICATED", "intermediate", "Peer authenticated", "AUTH_REQUESTED")
        add_state("AUTH_REJECTED", "final", "Authentication refused; session closed", "AUTH_REQUESTED")
        link("IDLE", "AUTH_REQUESTED", "send_auth_req")
        link("AUTH_REQUESTED", "AUTHENTICATED", "auth_ok")
        link("AUTH_REQUESTED", "AUTH_REJECTED", "auth_fail")
        ready = "AUTHENTICATED"

    add_state("MSG_SENT", "intermediate", "Payload transmitted", ready)
    link(ready, "MSG_SENT", "send_msg")

    if ack:
        add_state("ACK_RECEIVED", "intermediate", "Receiver acknowledged payload", "MSG_SENT")
        add_state("COMPLETED", "final", "Session finished successfully", "ACK_RECEIVED")
        link("MSG_SENT", "ACK_RECEIVED", "recv_ack")
        link("ACK_RECEIVED", "COMPLETED", "finish")
        prev = "MSG_SENT"
        for k in range(1, max(N, 1) + 1):
            tid = f"TIMEOUT_{k}"
            add_state(tid, "deadlock" if N == 0 else "intermediate",
                      f"No ACK within {T:g}s (attempt {k})", prev)
            link(prev, tid, "timeout", "timeout")
            if k <= N:
                rid = f"RETRANSMIT_{k}"
                add_state(rid, "intermediate", f"Payload resent ({k}/{N})", tid)
                link(tid, rid, "retransmit", "retransmit")
                link(rid, "ACK_RECEIVED", "recv_ack")
                prev = rid
        if N >= 1:
            add_state("ABORTED", "final", "Retry budget exhausted; session aborted", f"TIMEOUT_{N}")
            link(f"TIMEOUT_{N}", "ABORTED", "retries_exhausted")
    else:
        add_state("COMPLETED", "final", "Session finished (no acknowledgement required)", "MSG_SENT")
        link("MSG_SENT", "COMPLETED", "finish")

    # ---- Multi-party contention (circular wait) ---------------------------
    contend = S > 1 and R > 1 and auth
    if contend:
        add_state("LOCK_WAIT_A", "deadlock", "Sender-1 holds Receiver-1, waits for Receiver-2", "AUTH_REQUESTED")
        add_state("LOCK_WAIT_B", "deadlock", "Sender-2 holds Receiver-2, waits for Receiver-1", "LOCK_WAIT_A")
        link("AUTH_REQUESTED", "LOCK_WAIT_A", "contend")
        link("LOCK_WAIT_A", "LOCK_WAIT_B", "wait_peer")
        link("LOCK_WAIT_B", "LOCK_WAIT_A", "wait_peer")

    # ---- States defined but never reached ---------------------------------
    if auth and S > 1:
        add_unreachable("ORPHAN_AUTH_OK", "Auth success with no matching request")
        link("ORPHAN_AUTH_OK", "AUTHENTICATED", "auth_ok")
    if ack and N >= 2:
        add_unreachable("DUPLICATE_ACK", "Second ACK for an already acknowledged message")
        link("DUPLICATE_ACK", "ACK_RECEIVED", "dup_ack")
    if ack and N >= 1 and R > 1:
        add_unreachable("STALE_RETRANSMIT", "Retransmission to a receiver that already ACKed")
        link("STALE_RETRANSMIT", "MSG_SENT", "retransmit", "retransmit")

    reachability = []
    for s in states:
        p = paths.get(s["id"])
        reachability.append({"state": s["id"], "reachable": p is not None,
                             "depth": (len(p) - 1) if p else None, "shortest_path": p})

    # ---- Deadlocks ---------------------------------------------------------
    deadlocks: List[Dict[str, Any]] = []
    if ack and N == 0:
        deadlocks.append({
            "state": "TIMEOUT_1", "type": "no_outgoing_transition",
            "description": "A lost acknowledgement leaves the sender in TIMEOUT_1 with no retransmission "
                           "budget and no outgoing transition.",
            "path": paths["TIMEOUT_1"], "involved": ["Sender-1", "Receiver-1"]})
    if contend:
        for sid in ("LOCK_WAIT_A", "LOCK_WAIT_B"):
            deadlocks.append({
                "state": sid, "type": "circular_wait",
                "description": "Two senders each hold one receiver and wait for the other's receiver. "
                               "The cycle LOCK_WAIT_A <-> LOCK_WAIT_B has no exit.",
                "path": paths[sid], "involved": ["Sender-1", "Sender-2", "Receiver-1", "Receiver-2"]})

    # ---- Invalid transitions ----------------------------------------------
    invalid: List[Dict[str, Any]] = []
    if auth:
        invalid.append({"state": "IDLE", "event": "send_msg", "severity": "error",
                        "reason": "Message sent before authentication", "sequence": ["send_msg"]})
        invalid.append({"state": "AUTHENTICATED", "event": "send_auth_req", "severity": "warning",
                        "reason": "Duplicate authentication request", "sequence": ["send_auth_req", "auth_ok", "send_auth_req"]})
    if ack:
        invalid.append({"state": ready, "event": "recv_ack", "severity": "error",
                        "reason": "ACK received before any message was sent",
                        "sequence": (["send_auth_req", "auth_ok"] if auth else []) + ["recv_ack"]})
        invalid.append({"state": "ACK_RECEIVED", "event": "timeout", "severity": "warning",
                        "reason": "Timer fired after the ACK was already processed",
                        "sequence": (["send_auth_req", "auth_ok"] if auth else []) + ["send_msg", "recv_ack", "timeout"]})
    if ack and N >= 1:
        invalid.append({"state": "ABORTED", "event": "retransmit", "severity": "error",
                        "reason": "Retransmission attempted after abort", "sequence": ["...", "retries_exhausted", "retransmit"]})
    invalid.append({"state": "COMPLETED", "event": "send_msg", "severity": "warning",
                    "reason": "Transmission after session completion", "sequence": ["...", "finish", "send_msg"]})

    # ---- Simulation trace + timeout / retransmission events ----------------
    base = datetime.now().replace(microsecond=0)
    timeline: List[tuple] = []
    timeouts: List[Dict[str, Any]] = []
    retrans: List[Dict[str, Any]] = []

    def ts(ms: float) -> str:
        return (base + timedelta(milliseconds=ms)).isoformat(timespec="milliseconds")

    def emit(ms, snd, rcv, stage, event, frm, to, detail, level="info"):
        timeline.append((ms, {"timestamp": ts(ms), "sender": snd, "receiver": rcv, "stage": stage,
                              "event": event, "from_state": frm, "to_state": to, "detail": detail, "level": level}))

    contention_end = 0.0
    for i in range(min(S, 3)):
        snd, rcv = f"Sender-{i + 1}", f"Receiver-{i % R + 1}"
        t, state = i * 120.0, "IDLE"
        if auth:
            emit(t, snd, rcv, "auth_request", "Authentication request", "IDLE", "AUTH_REQUESTED",
                 f"Credentials presented to {rcv}")
            t, state = t + 45, "AUTH_REQUESTED"
            if contend and i < 2:
                lock = "LOCK_WAIT_A" if i == 0 else "LOCK_WAIT_B"
                other = "Receiver-2" if i == 0 else "Receiver-1"
                emit(t, snd, rcv, "deadlock", "Lock contention", "AUTH_REQUESTED", lock,
                     f"Holding {rcv}, waiting for {other}", "warning")
                contention_end = max(contention_end, t)
                continue
            emit(t, snd, rcv, "auth_success", "Authentication success", "AUTH_REQUESTED", "AUTHENTICATED",
                 "Session key established", "success")
            t, state = t + 30, "AUTHENTICATED"
        emit(t, snd, rcv, "message_sent", "Message sent", state, "MSG_SENT", f"Payload #{i + 1} transmitted to {rcv}")
        t, state = t + 20, "MSG_SENT"
        if not ack:
            emit(t, snd, rcv, "completed", "Communication completed", "MSG_SENT", "COMPLETED",
                 "Delivered without acknowledgement", "success")
            continue

        stuck = N == 0 and i == 0
        fails = 1 if stuck else (min(1, N) if i == 0 else min(2, N) if i == 1 else 0)
        for a in range(1, fails + 1):
            t += T * 1000
            tstate = f"TIMEOUT_{a}"
            emit(t, snd, rcv, "timeout", "Timeout", state, tstate, f"No ACK within {T:g}s (attempt {a})", "warning")
            timeouts.append({"timestamp": ts(t), "sender": snd, "receiver": rcv, "state": tstate,
                             "attempt": a, "timeout_seconds": T})
            if stuck:
                break
            t += 25
            rstate = f"RETRANSMIT_{a}"
            emit(t, snd, rcv, "retransmission", "Retransmission", tstate, rstate, f"Attempt {a}/{N}", "warning")
            retrans.append({"timestamp": ts(t), "sender": snd, "receiver": rcv, "attempt": a,
                            "max_attempts": N, "outcome": "success" if a == fails else "failed"})
            state = rstate
        if stuck:
            emit(t + 10, snd, rcv, "deadlock", "Deadlock", "TIMEOUT_1", "TIMEOUT_1",
                 "Max retransmissions = 0: no way to recover from a lost ACK", "error")
            continue
        t += 60
        emit(t, snd, rcv, "ack_received", "Acknowledgement received", state, "ACK_RECEIVED", f"ACK from {rcv}", "success")
        emit(t + 15, snd, rcv, "completed", "Communication completed", "ACK_RECEIVED", "COMPLETED",
             "Session closed", "success")

    if contend:
        emit(contention_end + 50, "System", "-", "deadlock", "Deadlock", "LOCK_WAIT_A", "LOCK_WAIT_B",
             "Circular wait: Sender-1 holds Receiver-1 and wants Receiver-2; Sender-2 holds Receiver-2 and wants Receiver-1",
             "error")

    timeline.sort(key=lambda x: x[0])
    trace = [{"step": n, **e} for n, (_, e) in enumerate(timeline, start=1)]

    # ---- Summary + status ---------------------------------------------------
    unreachable_n = sum(1 for r in reachability if not r["reachable"])
    summary = {
        "total_states": len(states), "reachable_states": len(states) - unreachable_n,
        "unreachable_states": unreachable_n, "deadlocks": len(deadlocks),
        "invalid_sequences": len(invalid), "total_transitions": len(transitions),
        "timeout_events": len(timeouts), "retransmission_events": len(retrans),
        "duration_ms": round(3.2 + 0.4 * len(states) * S * R, 1),
    }
    if deadlocks:
        status, reason = "FAIL", f"{len(deadlocks)} deadlock state(s) reachable from the initial state"
    elif unreachable_n or T < 2:
        status = "WARNING"
        reason = (f"{unreachable_n} state(s) can never be reached" if unreachable_n
                  else f"Timeout of {T:g}s is aggressive and may trigger spurious retransmissions")
    else:
        status, reason = "PASS", "No deadlocks; every defined state is reachable"

    return {"status": status, "status_reason": reason, "summary": summary, "states": states,
            "transitions": transitions, "reachability": reachability, "deadlocks": deadlocks,
            "invalid_transitions": invalid, "timeout_events": timeouts, "retransmission_events": retrans,
            "simulation_trace": trace}
