
# ProtocolGuard

**Communication Protocol Verification and Deadlock Detection System**

ProtocolGuard models communication protocols using Deterministic Finite Automata (DFAs), composes them into product automata, and checks reachability, deadlocks, unreachable states and invalid sequences.

## Features

- DFA-based protocol modelling
- Synchronous product automata
- Reachability analysis using BFS
- Deadlock detection and counterexample traces
- Streamlit dashboard and visualization
- Protocol configuration and simulation
- Flask API for backend analysis
- Mock data for frontend demonstration

## Project Structure

```text
ProtocolGuard/
├── app.py
├── api_server.py
├── core/
│   ├── dfa.py
│   ├── product_automata.py
│   ├── reachability.py
│   ├── deadlock.py
│   └── protocol.py
├── frontend/
│   ├── dashboard.py
│   ├── configuration.py
│   ├── results.py
│   ├── visualization.py
│   ├── simulation.py
│   ├── backend_adapter.py
│   └── mock_data.py
├── tests/
├── docs/
└── requirements.txt
```

## Installation

```bash
python -m venv .venv
```

Activate on Windows:

```powershell
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## Run Streamlit Frontend

```bash
python -m streamlit run app.py
```

Open: http://localhost:8501

The frontend supports mock data for demonstration.

## Run Flask Backend API

```bash
python api_server.py
```

The API runs locally and provides:

`POST /api/analyze`

## Run Tests

```bash
pytest
```

## Technologies Used

- Python
- Streamlit
- Flask
- NetworkX
- Matplotlib
- Pytest

## Project Purpose

ProtocolGuard helps identify communication protocol errors, unreachable states and deadlocks through automated protocol verification and visualization.
