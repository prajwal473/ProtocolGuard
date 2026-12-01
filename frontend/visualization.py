"""State-transition graph (NetworkX layout + Matplotlib rendering)."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import networkx as nx  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

from . import theme  # noqa: E402
from .state import CATEGORY_LABELS, get_result, goto, is_stale, state_categories  # noqa: E402

NODE_STYLE = {
    "initial": {"color": "#3B82F6", "marker": "D", "label": "Initial state"},
    "intermediate": {"color": "#06B6D4", "marker": "o", "label": "Intermediate state"},
    "final": {"color": "#22C55E", "marker": "s", "label": "Final state"},
    "deadlock": {"color": "#EF4444", "marker": "h", "label": "Deadlock state"},
    "unreachable": {"color": "#94A3B8", "marker": "o", "label": "Unreachable state"},
}
EDGE_STYLE = {
    "normal": {"color": "#6B8CE8", "label": "Transition"},
    "timeout": {"color": "#F59E0B", "label": "Timeout transition"},
    "retransmit": {"color": "#A78BFA", "label": "Retransmission"},
}
NODE_SIZE = 1100


# --------------------------------------------------------------------------
# Graph construction (pure functions - no Streamlit calls)
# --------------------------------------------------------------------------
def build_graph(result: Dict[str, Any], show_unreachable: bool = True) -> nx.DiGraph:
    """Build a DiGraph from ``result['states']`` and ``result['transitions']``."""
    cats = state_categories(result)
    G = nx.DiGraph()
    dropped = set()
    for s in result.get("states", []):
        if cats[s["id"]] == "unreachable" and not show_unreachable:
            dropped.add(s["id"])
            continue
        G.add_node(s["id"], category=cats[s["id"]], description=s.get("description", ""))

    for t in result.get("transitions", []):
        u, v = t["source"], t["target"]
        if u in dropped or v in dropped:
            continue
        for n in (u, v):  # transition mentions a state the backend did not list
            if n not in G:
                G.add_node(n, category="intermediate", description="(not listed in states)")
        if G.has_edge(u, v):
            ev = G[u][v]["event"]
            G[u][v]["event"] = ev if t["event"] in ev.split(" / ") else f"{ev} / {t['event']}"
        else:
            G.add_edge(u, v, event=t["event"], kind=t["kind"])
    return G


def compute_layout(G: nx.DiGraph, result: Dict[str, Any]):
    """Layered layout.

    x = BFS depth from the initial state (taken from ``result['reachability']``;
    derived from the graph for layout only if the backend omitted it).
    Unreachable states go in their own row underneath, below the state they feed into.

    Returns ``(pos, headers, unreachable_y)``.
    """
    depth = {r["state"]: r.get("depth") for r in result.get("reachability", [])}
    initial = [n for n, d in G.nodes(data=True) if d["category"] == "initial"]
    fallback: Dict[str, int] = {}
    for root in initial:
        for n, d in nx.single_source_shortest_path_length(G, root).items():
            fallback[n] = min(d, fallback.get(n, d))

    columns: Dict[str, int] = {}
    for n, d in G.nodes(data=True):
        if d["category"] != "unreachable":
            col = depth.get(n)
            columns[n] = int(col) if col is not None else fallback.get(n, 0)

    layers: Dict[int, list] = {}
    for n in G.nodes:  # insertion order keeps the layout stable between runs
        if n in columns:
            layers.setdefault(columns[n], []).append(n)
    pos: Dict[str, Tuple[float, float]] = {}
    for col, nodes in layers.items():
        for i, n in enumerate(nodes):
            pos[n] = (float(col), (len(nodes) - 1) / 2 - i)

    max_layer = max((len(v) for v in layers.values()), default=1)
    unreachable = [n for n, d in G.nodes(data=True) if d["category"] == "unreachable"]
    unreachable_y = None
    if unreachable:
        unreachable_y = -(max_layer - 1) / 2 - 1.5
        used: list = []
        for n in unreachable:
            targets = [columns[v] for _, v in G.out_edges(n) if v in columns]
            x = float(min(targets)) if targets else float(max(columns.values(), default=0) + 1)
            while any(abs(x - u) < 0.9 for u in used):
                x += 1.0
            used.append(x)
            pos[n] = (x, unreachable_y)
    headers = {c: f"depth {c}" for c in layers}
    return pos, headers, unreachable_y


def _label_point(ax, p, q, rad: float):
    """Midpoint of an arc3 edge (matplotlib computes arc3 curvature in display space)."""
    if rad == 0:
        return ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
    P, Q = ax.transData.transform(p), ax.transData.transform(q)
    mid, d = (P + Q) / 2, Q - P
    ctrl = mid + rad * np.array([d[1], -d[0]])
    return tuple(ax.transData.inverted().transform(0.5 * mid + 0.5 * ctrl))


def draw_graph(G: nx.DiGraph, result: Dict[str, Any], show_edge_labels: bool = True):
    pos, headers, unreachable_y = compute_layout(G, result)
    main = {n: p for n, p in pos.items() if p[1] != unreachable_y}
    ncols = int(max((x for x, _ in pos.values()), default=0)) + 1
    max_layer = max((sum(1 for p in main.values() if p[0] == c) for c in {p[0] for p in main.values()}), default=1)
    rows = max_layer + (1.6 if unreachable_y is not None else 0)
    fig, ax = plt.subplots(figsize=(min(24, max(10, 1.75 * ncols + 1)), max(5.0, 1.3 * rows + 2.2)))
    fig.patch.set_facecolor(theme.PANEL)
    ax.set_facecolor(theme.PANEL)
    ax.axis("off")
    fig.subplots_adjust(left=0.01, right=0.99, top=0.96, bottom=0.14)
    ax.set_xlim(-0.6, ncols - 0.4)
    ax.set_ylim((unreachable_y if unreachable_y is not None else -(max_layer - 1) / 2) - 1.0, (max_layer - 1) / 2 + 1.0)

    # Edges
    for idx, (u, v, data) in enumerate(G.edges(data=True)):
        span = abs(pos[u][0] - pos[v][0])
        if u == v:
            rad = 0.0
        elif G.has_edge(v, u):
            rad = 0.22
        elif span > 1:
            rad = 0.28 if idx % 2 == 0 else -0.28
        elif span == 0:
            rad = 0.3
        else:
            rad = 0.0
        touches_unreachable = "unreachable" in (G.nodes[u]["category"], G.nodes[v]["category"])
        color = theme.SLATE if touches_unreachable else EDGE_STYLE[data["kind"]]["color"]
        nx.draw_networkx_edges(G, pos, edgelist=[(u, v)], ax=ax, edge_color=color, width=1.5,
                               arrows=True, arrowstyle="-|>", arrowsize=13, node_size=NODE_SIZE,
                               connectionstyle=f"arc3,rad={rad}", style="dashed" if touches_unreachable else "solid")
        if show_edge_labels and data["event"] and u != v:
            lx, ly = _label_point(ax, pos[u], pos[v], rad)
            ax.text(lx, ly, data["event"], fontsize=6.5, color=theme.TEXT, ha="center", va="center", zorder=5,
                    bbox={"boxstyle": "round,pad=0.15", "fc": theme.NAVY, "ec": "none", "alpha": 0.9})

    # Nodes (one call per category so shape and colour both encode the type)
    for cat, style in NODE_STYLE.items():
        nodes = [n for n, d in G.nodes(data=True) if d["category"] == cat]
        if not nodes:
            continue
        hollow = cat == "unreachable"
        nx.draw_networkx_nodes(G, pos, nodelist=nodes, ax=ax, node_size=NODE_SIZE, node_shape=style["marker"],
                               node_color=theme.NAVY if hollow else style["color"],
                               edgecolors=style["color"], linewidths=2.2 if hollow else 1.2)
    for n, (x, y) in pos.items():
        ax.text(x, y - 0.3, n.replace("_", "\n", 1), fontsize=7.5, color=theme.TEXT, ha="center", va="top", zorder=6)
    for col, text in headers.items():
        ax.text(col, ax.get_ylim()[1] - 0.05, text, fontsize=8, color=theme.MUTED, ha="center", va="top")
    if unreachable_y is not None:
        ax.text(-0.55, unreachable_y, "Unreachable\nstates", fontsize=8, color=theme.MUTED, ha="left", va="center")

    # Legend
    handles = [Line2D([0], [0], marker=s["marker"], color="none", markersize=10, label=s["label"],
                      markerfacecolor=theme.NAVY if c == "unreachable" else s["color"],
                      markeredgecolor=s["color"], markeredgewidth=1.8) for c, s in NODE_STYLE.items()]
    handles += [Line2D([0], [0], color=e["color"], lw=2, label=e["label"]) for e in EDGE_STYLE.values()]
    fig.legend(handles=handles, loc="lower center", ncol=4, frameon=True, facecolor=theme.NAVY,
               edgecolor=theme.BORDER, labelcolor=theme.TEXT, fontsize=8.5)
    return fig


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------
def render() -> None:
    theme.page_header("State transition graph",
                      "Directed graph of the protocol automaton, built from the backend's states and transitions.")
    result = get_result()
    if not result or not result.get("states"):
        theme.empty_state("No states to draw. Run a verification (or check that the backend returns 'states').")
        st.button("Go to configuration", on_click=goto, args=("Configuration",))
        return
    if is_stale():
        st.warning("The configuration has changed since this graph was generated. Re-run verification to refresh it.")

    c1, c2, c3 = st.columns([1, 1, 2])
    with c1:
        labels = st.toggle("Edge labels", value=True)
    with c2:
        unreachable = st.toggle("Show unreachable states", value=True)

    G = build_graph(result, show_unreachable=unreachable)
    if G.number_of_nodes() == 0:
        theme.empty_state("Nothing to display with the current filters.")
        return
    cats = state_categories(result)
    with c3:
        st.caption(f"{G.number_of_nodes()} states \u00b7 {G.number_of_edges()} transitions \u00b7 "
                   f"{sum(1 for c in cats.values() if c == 'deadlock')} deadlock \u00b7 "
                   f"{sum(1 for c in cats.values() if c == 'unreachable')} unreachable")

    fig = draw_graph(G, result, show_edge_labels=labels)
    st.pyplot(fig)
    plt.close(fig)

    with st.expander("State inspector", expanded=False):
        names = list(G.nodes)
        pick = st.selectbox("State", names, key="viz_inspect")
        info = G.nodes[pick]
        theme.html_block(f'{theme.tone_pill(CATEGORY_LABELS[info["category"]], "info")} '
                         f'<span style="color:{theme.MUTED}">&nbsp;{theme.esc(info.get("description", ""))}</span>')
        left, right = st.columns(2)
        with left:
            st.markdown("**Outgoing**")
            rows = [{"Event": d["event"], "To": v, "Kind": d["kind"]} for _, v, d in G.out_edges(pick, data=True)]
            theme.show_df(pd.DataFrame(rows, columns=["Event", "To", "Kind"]))
        with right:
            st.markdown("**Incoming**")
            rows = [{"Event": d["event"], "From": u, "Kind": d["kind"]} for u, _, d in G.in_edges(pick, data=True)]
            theme.show_df(pd.DataFrame(rows, columns=["Event", "From", "Kind"]))
