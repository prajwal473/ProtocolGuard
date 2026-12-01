# ProtocolGuard

**Communication protocol verification and deadlock detection.** Multi-party protocols are modelled
as DFAs, composed into a product automaton and checked by state-space exploration for
unreachable states, deadlocks and invalid sequences, covering authentication, acknowledgements,
timeouts and retransmission.

This repository part is the **Streamlit frontend**. It runs on its own with mock data and plugs into
the verification engine in `core/` through a single adapter (see
[`docs/BACKEND_INTEGRATION.md`](docs/BACKEND_INTEGRATION.md)).

## Install

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run

```bash
streamlit run app.py
```

Opens at http://localhost:8501. No backend is required: without `core/api.py` the app uses mock data.

## Pages

| Page | What it does |
|---|---|
| Dashboard | Headline metrics (states, reachable/unreachable, deadlocks, invalid sequences), overall status, check summary |
| Configuration | Senders, receivers, authentication, acknowledgements, timeout, max retransmissions, presets, **Start verification** |
| Verification Results | Reachability, unreachable states, deadlocks (with path), invalid transitions, timeouts, retransmissions, JSON export |
| State Graph | NetworkX/Matplotlib directed graph: initial / intermediate / final / deadlock / unreachable, legend, state inspector |
| Simulation | Step, back, play and reset through the event trace with a timestamped log and a 7-stage tracker |

## 2-minute demo script (mock data)

1. **Dashboard** shows the default run: `WARNING` (2 unreachable states).
2. **Configuration** -> preset *Contention (2 x 2)* -> **Start verification** -> `FAIL`, circular wait.
3. **State Graph**: the two red hexagons are the deadlock cycle; hollow grey nodes are unreachable.
4. **Verification Results** -> *Deadlocks* tab: expand the entry to see the path from the initial state.
5. **Simulation**: press **Step** (or **Play all**) to watch the counterexample unfold in the event log.
6. Preset *Baseline (1 x 1)* -> **Start verification** -> `PASS`.

## Connecting the real backend

1. Create `core/api.py` exposing `verify_protocol(config: dict) -> dict`.
2. `PROTOCOLGUARD_BACKEND=backend streamlit run app.py` (no silent mock fallback while integrating).
3. Match the shape in `docs/BACKEND_INTEGRATION.md` / `docs/sample_result.json`.

## Layout

```
ProtocolGuard/
├── app.py                      # entry point, sidebar navigation
├── frontend/
│   ├── backend_adapter.py      # the only bridge to core/ (+ normalization, schema docs)
│   ├── mock_data.py            # config-aware sample results
│   ├── state.py  theme.py      # shared session helpers / styling
│   ├── dashboard.py  configuration.py  results.py  visualization.py  simulation.py
├── core/                       # backend (not touched by the frontend)
├── docs/                       # integration guide + sample result JSON
├── .streamlit/config.toml      # dark navy theme
└── requirements.txt
```

## Known limitations

* Mock data models one representative channel plus a contention scenario; it is **not** a verifier.
* Graph layout is a layered layout; very large automata (100+ states) will be crowded. Use the
  "Show unreachable states" toggle and the state inspector.
* **Play all** blocks the script while it runs (Streamlit's execution model); press any control to interrupt.
