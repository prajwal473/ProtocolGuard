# Backend integration guide

The frontend never imports anything from `core/` directly. All data flows through
one file, `frontend/backend_adapter.py`, which returns a normalized result dict that
every page reads. Replacing the mock with your engine means changing **one function call**.

## 1. Wiring it up (the 2-minute path)

Create `core/api.py` (or any module) that exposes:

```python
def verify_protocol(config: dict) -> dict:
    ...  # build DFAs, product automaton, run reachability / deadlock detection
    return result   # shape described below
```

Then run the app normally. With the default `PROTOCOLGUARD_BACKEND=auto`, the frontend imports
`core.api.verify_protocol`; if it is missing it falls back to mock data. The sidebar shows which
source is active ("Mock data" vs "Verification backend").

| Env var | Default | Meaning |
|---|---|---|
| `PROTOCOLGUARD_BACKEND` | `auto` | `mock` = never call backend, `backend` = never fall back to mock (errors are shown), `auto` = try backend, else mock |
| `PROTOCOLGUARD_BACKEND_MODULE` | `core.api` | Module that contains the entry point |
| `PROTOCOLGUARD_BACKEND_FUNCTION` | `verify_protocol` | Function name |

Use `PROTOCOLGUARD_BACKEND=backend` while integrating, so a broken backend is never masked by mock data.

If your engine already has a different entry point or different key names, either wrap it in a small
`verify_protocol`, or edit `adapt_backend_result()` in `frontend/backend_adapter.py` (the single
translation hook).

## 2. Input: `config`

```json
{
  "num_senders": 2,
  "num_receivers": 1,
  "require_auth": true,
  "require_ack": true,
  "timeout_seconds": 5.0,
  "max_retransmissions": 2
}
```

## 3. Output: `result`

A complete example generated from the mock is in `docs/sample_result.json`.
**All fields are optional**; missing ones are filled with safe defaults and a note is shown in the UI.

```jsonc
{
  "status": "PASS | FAIL | WARNING",       // overall verdict
  "status_reason": "2 deadlock state(s)…", // one-line explanation (optional)
  "generated_at": "2026-12-01T10:15:00",   // ISO-8601 (optional)

  "summary": {                              // any missing counter is derived from the lists below
    "total_states": 14,
    "reachable_states": 12,
    "unreachable_states": 2,
    "deadlocks": 0,
    "invalid_sequences": 6,
    "total_transitions": 15,
    "timeout_events": 3,
    "retransmission_events": 3,
    "duration_ms": 8.9
  },

  "states": [                               // nodes of the (product) automaton
    {"id": "IDLE", "label": "IDLE", "type": "initial", "description": "Session not started"}
    // type: "initial" | "intermediate" | "final" | "deadlock"
  ],

  "transitions": [                          // edges
    {"source": "IDLE", "target": "AUTH_REQUESTED", "event": "send_auth_req", "kind": "normal"}
    // kind: "normal" | "timeout" | "retransmit"  (controls edge colour)
  ],

  "reachability": [                         // one entry per state
    {"state": "MSG_SENT", "reachable": true, "depth": 3,
     "shortest_path": ["IDLE", "AUTH_REQUESTED", "AUTHENTICATED", "MSG_SENT"]},
    {"state": "ORPHAN_AUTH_OK", "reachable": false, "depth": null, "shortest_path": null}
  ],

  "deadlocks": [
    {"state": "LOCK_WAIT_A", "type": "circular_wait",   // free text, e.g. no_outgoing_transition
     "description": "…", "path": ["IDLE", "AUTH_REQUESTED", "LOCK_WAIT_A"],
     "involved": ["Sender-1", "Sender-2", "Receiver-1", "Receiver-2"]}
  ],

  "invalid_transitions": [
    {"state": "IDLE", "event": "send_msg", "reason": "Message sent before authentication",
     "severity": "error",                     // "error" | "warning"
     "sequence": ["send_msg"]}
  ],

  "timeout_events": [
    {"timestamp": "2026-12-01T10:15:05.045", "sender": "Sender-1", "receiver": "Receiver-1",
     "state": "TIMEOUT_1", "attempt": 1, "timeout_seconds": 5.0}
  ],

  "retransmission_events": [
    {"timestamp": "2026-12-01T10:15:05.070", "sender": "Sender-1", "receiver": "Receiver-1",
     "attempt": 1, "max_attempts": 2, "outcome": "success"}   // success | failed | pending
  ],

  "simulation_trace": [                     // ordered events for the Simulation page
    {"step": 1, "timestamp": "2026-12-01T10:15:00.000", "sender": "Sender-1", "receiver": "Receiver-1",
     "stage": "auth_request",               // see stages below
     "event": "Authentication request", "from_state": "IDLE", "to_state": "AUTH_REQUESTED",
     "detail": "Credentials presented", "level": "info"}   // info | success | warning | error
  ]
}
```

**Simulation stages** (`stage` field) map to the 7-step tracker: `auth_request`, `auth_success`,
`message_sent`, `ack_received`, `timeout`, `retransmission`, `completed`. A `deadlock` stage is also
understood. Stages absent from a trace are shown as "not in this run".

## 4. Rules the frontend relies on

* `state.id` values are unique, and `transitions[*].source/target` and `reachability[*].state` refer to them.
* A state that is **unreachable** must be flagged in `reachability`, not omitted. It is drawn hollow.
* A **deadlock** is a state listed in `deadlocks` or with `type: "deadlock"`; unreachable wins if both apply.
* `depth` (BFS distance from the initial state) drives the graph layout; if omitted, the layout derives it.
* Counts in `summary` should match the lists. If they disagree, `summary` is what the dashboard shows.
* An empty or non-dict return is shown as **WARNING: "nothing was verified"**, never as PASS.

## 5. Checklist for swapping in the real engine

1. Create `core/api.py` with `verify_protocol(config) -> dict`.
2. `PROTOCOLGUARD_BACKEND=backend streamlit run app.py`
3. Open the **Dashboard**: the sidebar should say *Source: Verification backend*.
4. Look at the yellow notes about missing fields; each tells you which key to add.
5. Compare against `docs/sample_result.json` for the exact shape.
