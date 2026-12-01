# ProtocolGuard

Verify communication protocols by modelling each participant as a DFA, composing them
into a synchronous product, and checking reachability and deadlocks.

## Structure
- `core/dfa.py` – DFA model
- `core/product_automata.py` – synchronous product (shared symbols sync, private ones interleave)
- `core/reachability.py` – BFS reachability and shortest traces
- `core/deadlock.py` – deadlock detection with counterexample traces
- `core/protocol.py` – high-level Protocol wrapper
- `app.py` – Flask API (`POST /api/analyze`)
- `frontend/` – web UI

## Run
```
pip install -r requirements.txt
python app.py
pytest
```
