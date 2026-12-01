"""Backend integration layer for the ProtocolGuard frontend.

This is the ONLY module that knows where verification results come from.
Everything else in ``frontend/`` consumes the normalized dict returned by
:func:`run_verification`.

How results are produced
------------------------
``PROTOCOLGUARD_BACKEND`` environment variable:

* ``auto`` (default) - call the real backend if it can be imported, otherwise
  fall back to mock data.
* ``mock``           - always use mock data.
* ``backend``        - always use the real backend; no fallback (errors are
  reported in the UI instead of being hidden).

The real backend is expected at ``core/api.py`` exposing::

    def verify_protocol(config: dict) -> dict: ...

Override the location with ``PROTOCOLGUARD_BACKEND_MODULE`` and
``PROTOCOLGUARD_BACKEND_FUNCTION``. If your backend uses different key names,
edit :func:`adapt_backend_result` - the one translation hook.

Config (input) schema
---------------------
::

    {
      "num_senders": int,            # >= 1
      "num_receivers": int,          # >= 1
      "require_auth": bool,
      "require_ack": bool,
      "timeout_seconds": float,
      "max_retransmissions": int     # >= 0
    }

Result (output) schema - see docs/BACKEND_INTEGRATION.md for full details
-------------------------------------------------------------------------
::

    {
      "status": "PASS" | "FAIL" | "WARNING",
      "status_reason": str,                      # optional
      "generated_at": ISO-8601 str,              # optional
      "summary": {total_states, reachable_states, unreachable_states,
                  deadlocks, invalid_sequences, total_transitions,
                  timeout_events, retransmission_events, duration_ms},
      "states":       [{id, label, type, description}],
      "transitions":  [{source, target, event, kind}],
      "reachability": [{state, reachable, depth, shortest_path}],
      "deadlocks":    [{state, type, description, path, involved}],
      "invalid_transitions":   [{state, event, reason, severity, sequence}],
      "timeout_events":        [{timestamp, sender, receiver, state, attempt, timeout_seconds}],
      "retransmission_events": [{timestamp, sender, receiver, attempt, max_attempts, outcome}],
      "simulation_trace":      [{step, timestamp, sender, receiver, stage, event,
                                 from_state, to_state, detail, level}]
    }

Every field is optional: :func:`normalize_result` fills gaps so the UI never
crashes on partial data, and records what it had to fix in ``result["_warnings"]``.
"""
from __future__ import annotations

import importlib
import os
from datetime import datetime
from typing import Any, Dict, List

DEFAULT_CONFIG: Dict[str, Any] = {
    "num_senders": 2,
    "num_receivers": 1,
    "require_auth": True,
    "require_ack": True,
    "timeout_seconds": 5.0,
    "max_retransmissions": 2,
}

BACKEND_MODE = os.getenv("PROTOCOLGUARD_BACKEND", "auto").lower()
BACKEND_MODULE = os.getenv("PROTOCOLGUARD_BACKEND_MODULE", "core.api")
BACKEND_FUNCTION = os.getenv("PROTOCOLGUARD_BACKEND_FUNCTION", "verify_protocol")

VALID_STATUS = ("PASS", "FAIL", "WARNING")
STATE_TYPES = ("initial", "intermediate", "final", "deadlock")
TRANSITION_KINDS = ("normal", "timeout", "retransmit")


class BackendUnavailable(Exception):
    """The real backend module/function could not be found."""


# --------------------------------------------------------------------------
# Public entry point
# --------------------------------------------------------------------------
def run_verification(config: Dict[str, Any]) -> Dict[str, Any]:
    """Run verification for ``config`` and return a normalized result dict."""
    config = {**DEFAULT_CONFIG, **(config or {})}
    notes: List[str] = []
    raw: Any = None
    source = "mock"
    use_mock = True

    if BACKEND_MODE in ("auto", "backend"):
        try:
            raw = adapt_backend_result(_call_backend(config))
            source, use_mock = "backend", False  # even an empty reply counts as the backend's answer
        except BackendUnavailable as exc:
            if BACKEND_MODE == "backend":
                return _error_result(config, f"Backend not available: {exc}")
        except Exception as exc:  # backend crashed: surface it, don't hide it
            if BACKEND_MODE == "backend":
                return _error_result(config, f"Backend raised {type(exc).__name__}: {exc}")
            notes.append(f"Backend raised {type(exc).__name__}: {exc} - showing mock data instead.")

    if use_mock:
        from .mock_data import generate_mock_result

        raw = generate_mock_result(config)

    result = normalize_result(raw, config, source)
    result["_warnings"] = notes + result["_warnings"]
    return result


def _call_backend(config: Dict[str, Any]) -> Any:
    try:
        module = importlib.import_module(BACKEND_MODULE)
    except ModuleNotFoundError as exc:
        missing = exc.name or ""
        if missing == BACKEND_MODULE or BACKEND_MODULE.startswith(missing + "."):
            raise BackendUnavailable(f"module '{BACKEND_MODULE}' not found") from exc
        raise  # the backend exists but one of ITS imports is missing
    fn = getattr(module, BACKEND_FUNCTION, None)
    if not callable(fn):
        raise BackendUnavailable(f"'{BACKEND_MODULE}.{BACKEND_FUNCTION}' is not defined")
    return fn(dict(config))


def adapt_backend_result(raw: Any) -> Any:
    """Translation hook: map your backend's output to the schema above.

    Default is identity (backend already returns the documented schema).
    Example, if your backend names things differently::

        raw["states"] = [{"id": s.name, "type": s.kind} for s in raw["nodes"]]
    """
    return raw


# --------------------------------------------------------------------------
# Normalization (graceful handling of empty / partial backend data)
# --------------------------------------------------------------------------
def _dicts(value: Any) -> List[Dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def normalize_result(raw: Any, config: Dict[str, Any], source: str = "backend") -> Dict[str, Any]:
    warnings: List[str] = []
    no_data = not isinstance(raw, dict) or not raw
    if no_data:
        warnings.append("The backend returned no data. Showing an empty result.")
        raw = {}

    states = []
    for s in _dicts(raw.get("states")):
        if "id" not in s:
            warnings.append("Skipped a state without an 'id'.")
            continue
        stype = s.get("type") if s.get("type") in STATE_TYPES else "intermediate"
        states.append({"id": str(s["id"]), "label": str(s.get("label", s["id"])),
                       "type": stype, "description": str(s.get("description", ""))})

    transitions = []
    for t in _dicts(raw.get("transitions")):
        if "source" not in t or "target" not in t:
            warnings.append("Skipped a transition without 'source'/'target'.")
            continue
        kind = t.get("kind") if t.get("kind") in TRANSITION_KINDS else "normal"
        transitions.append({"source": str(t["source"]), "target": str(t["target"]),
                            "event": str(t.get("event", "")), "kind": kind})

    reach_raw = _dicts(raw.get("reachability"))
    if states and not reach_raw:
        warnings.append("No reachability data supplied; assuming all states are reachable.")
        reach_raw = [{"state": s["id"], "reachable": True} for s in states]
    reachability = []
    for r in reach_raw:
        if "state" not in r:
            continue
        reachability.append({"state": str(r["state"]), "reachable": bool(r.get("reachable", True)),
                             "depth": r.get("depth"), "shortest_path": r.get("shortest_path")})

    deadlocks = [{"state": str(d.get("state", "?")), "type": str(d.get("type", "deadlock")),
                  "description": str(d.get("description", "")), "path": list(d.get("path") or []),
                  "involved": list(d.get("involved") or [])} for d in _dicts(raw.get("deadlocks"))]

    invalid = [{"state": str(i.get("state", "?")), "event": str(i.get("event", "?")),
                "reason": str(i.get("reason", "")),
                "severity": i.get("severity") if i.get("severity") in ("error", "warning") else "warning",
                "sequence": list(i.get("sequence") or [])} for i in _dicts(raw.get("invalid_transitions"))]

    timeouts = [{"timestamp": t.get("timestamp", ""), "sender": str(t.get("sender", "?")),
                 "receiver": str(t.get("receiver", "?")), "state": str(t.get("state", "")),
                 "attempt": t.get("attempt", 1), "timeout_seconds": t.get("timeout_seconds", config.get("timeout_seconds"))}
                for t in _dicts(raw.get("timeout_events"))]

    retrans = [{"timestamp": r.get("timestamp", ""), "sender": str(r.get("sender", "?")),
                "receiver": str(r.get("receiver", "?")), "attempt": r.get("attempt", 1),
                "max_attempts": r.get("max_attempts", config.get("max_retransmissions")),
                "outcome": str(r.get("outcome", "pending"))} for r in _dicts(raw.get("retransmission_events"))]

    trace = []
    for n, e in enumerate(_dicts(raw.get("simulation_trace")), start=1):
        trace.append({"step": e.get("step", n), "timestamp": e.get("timestamp", ""),
                      "sender": str(e.get("sender", "?")), "receiver": str(e.get("receiver", "?")),
                      "stage": str(e.get("stage", "")), "event": str(e.get("event", "")),
                      "from_state": str(e.get("from_state", "")), "to_state": str(e.get("to_state", "")),
                      "detail": str(e.get("detail", "")),
                      "level": e.get("level") if e.get("level") in ("info", "success", "warning", "error") else "info"})

    # Summary: trust the backend's numbers, fill gaps from the lists.
    unreachable_n = sum(1 for r in reachability if not r["reachable"])
    derived = {
        "total_states": len(states),
        "reachable_states": len(reachability) - unreachable_n,
        "unreachable_states": unreachable_n,
        "deadlocks": len(deadlocks),
        "invalid_sequences": len(invalid),
        "total_transitions": len(transitions),
        "timeout_events": len(timeouts),
        "retransmission_events": len(retrans),
        "duration_ms": None,
    }
    summary = {**derived, **{k: v for k, v in (raw.get("summary") or {}).items() if v is not None}}

    status = str(raw.get("status", "")).upper()
    reason = str(raw.get("status_reason", ""))
    if no_data:
        # Never present "nothing came back" as a pass.
        status, reason = "WARNING", "The backend returned no data, so nothing was verified."
    elif status not in VALID_STATUS:
        status = "FAIL" if summary["deadlocks"] else "WARNING" if summary["unreachable_states"] else "PASS"
        warnings.append("No valid 'status' supplied; inferred it from the summary.")

    return {
        "status": status,
        "status_reason": reason,
        "generated_at": raw.get("generated_at") or datetime.now().isoformat(timespec="seconds"),
        "source": source,
        "config": dict(raw.get("config") or config),
        "summary": summary,
        "states": states,
        "transitions": transitions,
        "reachability": reachability,
        "deadlocks": deadlocks,
        "invalid_transitions": invalid,
        "timeout_events": timeouts,
        "retransmission_events": retrans,
        "simulation_trace": trace,
        "_warnings": warnings,
    }


def _error_result(config: Dict[str, Any], message: str) -> Dict[str, Any]:
    result = normalize_result({}, config, "backend")
    result["status"] = "WARNING"
    result["status_reason"] = message
    result["_warnings"] = [message]
    return result
