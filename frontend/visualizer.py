"""State-machine and product-automaton visualization helpers for ProtocolGuard.

Uses NetworkX + Matplotlib when available, and always provides a crisp
zero-dependency pure-Python SVG renderer plus Graphviz DOT builder so state
diagrams render reliably in Streamlit without extra dependencies.
"""
from __future__ import annotations

from collections import defaultdict, deque
import html
import importlib.util
import math
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from core.dfa import DFA
from core.product_automata import GlobalState, ProductAutomaton, ProductTransition
from core.verifier import VerificationReport

from .report_utils import format_global_state


def has_networkx_matplotlib() -> bool:
    """Return True if both networkx and matplotlib are installed."""
    return (
        importlib.util.find_spec("networkx") is not None
        and importlib.util.find_spec("matplotlib") is not None
    )


def _compute_layered_positions(
    nodes: Sequence[object],
    initial_node: object,
    adjacency: Dict[object, List[object]],
    unreachable_nodes: Set[object],
) -> Tuple[Dict[object, Tuple[float, float]], int, int]:
    """Assign clean (x, y) coordinates using BFS depth layers."""
    depth: Dict[object, int] = {initial_node: 0}
    queue: deque[object] = deque([initial_node])
    while queue:
        curr = queue.popleft()
        for nxt in adjacency.get(curr, []):
            if nxt not in depth and nxt not in unreachable_nodes:
                depth[nxt] = depth[curr] + 1
                queue.append(nxt)

    layers: Dict[int, List[object]] = defaultdict(list)
    for node in nodes:
        if node in unreachable_nodes:
            continue
        node_depth = depth.get(node, 0)
        layers[node_depth].append(node)

    max_reachable_layer = max(layers.keys(), default=0)
    unreachable_list = [n for n in nodes if n in unreachable_nodes]
    if unreachable_list:
        layers[max_reachable_layer + 1] = unreachable_list

    max_layer_idx = max(layers.keys(), default=0)
    max_per_layer = max((len(items) for items in layers.values()), default=1)

    x_spacing = 200
    y_spacing = 120
    margin_x = 130
    margin_y = 95

    width = max(560, margin_x * 2 + max_layer_idx * x_spacing)
    height = max(280, margin_y * 2 + max(0, max_per_layer - 1) * y_spacing)

    positions: Dict[object, Tuple[float, float]] = {}
    for layer_idx, layer_nodes in sorted(layers.items()):
        x = margin_x + layer_idx * x_spacing
        count = len(layer_nodes)
        total_span = (count - 1) * y_spacing
        start_y = height / 2.0 - total_span / 2.0
        for pos_idx, node in enumerate(layer_nodes):
            positions[node] = (x, start_y + pos_idx * y_spacing)

    return positions, int(width), int(height)


def _render_edge_svg(
    src_pos: Tuple[float, float],
    dst_pos: Tuple[float, float],
    label: str,
    radius: float,
    bidirectional: bool,
    color: str = "#475569",
) -> str:
    """Render a directed edge (straight, curved, or self-loop) in SVG."""
    x1, y1 = src_pos
    x2, y2 = dst_pos
    safe_label = html.escape(label)

    if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
        loop_x = x1
        loop_y = y1 - radius
        path_d = (
            f"M {x1 - 12:.1f},{loop_y + 2:.1f} "
            f"C {x1 - 38:.1f},{y1 - radius - 48:.1f} "
            f"{x1 + 38:.1f},{y1 - radius - 48:.1f} "
            f"{x1 + 12:.1f},{loop_y + 2:.1f}"
        )
        lx, ly = loop_x, y1 - radius - 42
    else:
        dx = x2 - x1
        dy = y2 - y1
        dist = math.hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist
        px, py = -uy, ux

        offset = 24.0 if bidirectional else 0.0
        sx = x1 + ux * radius
        sy = y1 + uy * radius
        ex = x2 - ux * (radius + 6)
        ey = y2 - uy * (radius + 6)
        cx = (x1 + x2) / 2.0 + px * offset
        cy = (y1 + y2) / 2.0 + py * offset

        path_d = f"M {sx:.1f},{sy:.1f} Q {cx:.1f},{cy:.1f} {ex:.1f},{ey:.1f}"
        lx = 0.25 * sx + 0.5 * cx + 0.25 * ex
        ly = 0.25 * sy + 0.5 * cy + 0.25 * ey - 6

    pill_w = max(28, len(label) * 7 + 12)
    return (
        f'<path d="{path_d}" fill="none" stroke="{color}" stroke-width="1.8" '
        'marker-end="url(#pg-arrow)" />'
        f'<rect x="{lx - pill_w / 2:.1f}" y="{ly - 10:.1f}" '
        f'width="{pill_w:.1f}" height="18" rx="5" fill="#ffffff" '
        'fill-opacity="0.92" stroke="#cbd5e1" stroke-width="0.8" />'
        f'<text x="{lx:.1f}" y="{ly + 3:.1f}" text-anchor="middle" '
        'font-family="monospace" font-size="11" fill="#1e293b">'
        f"{safe_label}</text>"
    )


def _node_style(
    is_initial: bool,
    is_accepting: bool,
    is_unreachable: bool,
    is_deadlock: bool,
) -> Tuple[str, str, str, str]:
    """Return (fill, stroke, text_color, dash_attr) for a graph node."""
    if is_deadlock:
        return "#fee2e2", "#dc2626", "#7f1d1d", 'stroke-width="3"'
    if is_unreachable:
        return (
            "#f1f5f9",
            "#94a3b8",
            "#64748b",
            'stroke-width="1.8" stroke-dasharray="5,4"',
        )
    if is_accepting:
        return "#dcfce7", "#16a34a", "#14532d", 'stroke-width="2.5"'
    if is_initial:
        return "#dbeafe", "#2563eb", "#1e3a8a", 'stroke-width="2.5"'
    return "#eff6ff", "#3b82f6", "#1e293b", 'stroke-width="2"'


def render_dfa_svg(dfa: DFA) -> str:
    """Render a participant DFA as a self-contained SVG diagram."""
    adjacency: Dict[object, List[object]] = defaultdict(list)
    grouped_edges: Dict[Tuple[object, object], List[str]] = defaultdict(list)
    for (src, sym), dst in sorted(
        dfa.transitions.items(), key=lambda item: (str(item[0][0]), str(item[0][1]))
    ):
        adjacency[src].append(dst)
        grouped_edges[(src, dst)].append(str(sym))

    # Identify unreachable local states via BFS on this single DFA
    reachable_local = {dfa.initial_state}
    queue = deque([dfa.initial_state])
    while queue:
        curr = queue.popleft()
        for nxt in adjacency.get(curr, []):
            if nxt not in reachable_local:
                reachable_local.add(nxt)
                queue.append(nxt)

    ordered_nodes = sorted(dfa.states, key=str)
    unreachable_local = set(dfa.states) - reachable_local
    positions, width, height = _compute_layered_positions(
        ordered_nodes, dfa.initial_state, adjacency, unreachable_local
    )

    radius = 28.0
    parts: List[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" '
        'style="max-height:420px;background:#ffffff;border:1px solid #e2e8f0;'
        'border-radius:10px;" xmlns="http://www.w3.org/2000/svg">',
        "<defs>"
        '<marker id="pg-arrow" viewBox="0 0 10 10" refX="8" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#475569" />'
        "</marker>"
        "</defs>",
    ]

    for (src, dst), symbols in grouped_edges.items():
        bidirectional = (dst, src) in grouped_edges and src != dst
        parts.append(
            _render_edge_svg(
                positions[src],
                positions[dst],
                ", ".join(symbols),
                radius,
                bidirectional=bidirectional,
            )
        )

    for node in ordered_nodes:
        x, y = positions[node]
        is_init = node == dfa.initial_state
        is_acc = node in dfa.accepting_states
        is_unreach = node in unreachable_local
        fill, stroke, text_color, dash_attr = _node_style(
            is_init, is_acc, is_unreach, is_deadlock=False
        )
        if is_init:
            parts.append(
                f'<line x1="{x - radius - 34:.1f}" y1="{y:.1f}" '
                f'x2="{x - radius - 5:.1f}" y2="{y:.1f}" '
                'stroke="#2563eb" stroke-width="2.2" marker-end="url(#pg-arrow)" />'
            )
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" '
            f'fill="{fill}" stroke="{stroke}" {dash_attr} />'
        )
        if is_acc:
            parts.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius - 5:.1f}" '
                f'fill="none" stroke="{stroke}" stroke-width="1.5" />'
            )
        parts.append(
            f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle" '
            f'font-family="sans-serif" font-size="12" font-weight="600" '
            f'fill="{text_color}">{html.escape(str(node))}</text>'
        )

    parts.append("</svg>")
    return "".join(parts)


def render_product_svg(
    product_automaton: ProductAutomaton,
    transition_graph: Dict[GlobalState, List[ProductTransition]],
    report: VerificationReport,
    include_unreachable: bool = True,
) -> str:
    """Render the ProductAutomaton state graph highlighting reachability & deadlocks."""
    reachable = set(report.reachable_states)
    unreachable = set(report.unreachable_states) if include_unreachable else set()
    deadlocks = set(report.deadlock_states)

    all_nodes: List[GlobalState] = sorted(
        reachable | unreachable, key=format_global_state
    )
    adjacency: Dict[object, List[object]] = defaultdict(list)
    grouped_edges: Dict[Tuple[GlobalState, GlobalState], List[str]] = defaultdict(list)

    for src, edges in transition_graph.items():
        for edge in edges:
            adjacency[src].append(edge.next_state)
            grouped_edges[(src, edge.next_state)].append(
                f"P{edge.participant_index}:{edge.symbol}"
            )

    positions, width, height = _compute_layered_positions(
        all_nodes, report.initial_state, adjacency, set(unreachable)
    )

    max_label_len = max((len(format_global_state(n)) for n in all_nodes), default=6)
    rx = max(36.0, min(68.0, max_label_len * 4.2 + 14))
    ry = 24.0

    parts: List[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" '
        'style="max-height:520px;background:#ffffff;border:1px solid #e2e8f0;'
        'border-radius:10px;" xmlns="http://www.w3.org/2000/svg">',
        "<defs>"
        '<marker id="pg-arrow" viewBox="0 0 10 10" refX="8" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#475569" />'
        "</marker>"
        "</defs>",
    ]

    for (src, dst), labels in grouped_edges.items():
        bidirectional = (dst, src) in grouped_edges and src != dst
        parts.append(
            _render_edge_svg(
                positions[src],
                positions[dst],
                ", ".join(labels),
                rx * 0.85,
                bidirectional=bidirectional,
            )
        )

    for node in all_nodes:
        x, y = positions[node]
        is_init = node == report.initial_state
        is_acc = product_automaton.is_accepting(node)
        is_unreach = node in unreachable
        is_dead = node in deadlocks

        fill, stroke, text_color, dash_attr = _node_style(
            is_init, is_acc, is_unreach, is_dead
        )
        if is_init:
            parts.append(
                f'<line x1="{x - rx - 32:.1f}" y1="{y:.1f}" '
                f'x2="{x - rx - 5:.1f}" y2="{y:.1f}" '
                'stroke="#2563eb" stroke-width="2.2" marker-end="url(#pg-arrow)" />'
            )

        parts.append(
            f'<ellipse cx="{x:.1f}" cy="{y:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
            f'fill="{fill}" stroke="{stroke}" {dash_attr} />'
        )
        if is_acc and not is_dead:
            parts.append(
                f'<ellipse cx="{x:.1f}" cy="{y:.1f}" '
                f'rx="{rx - 4:.1f}" ry="{ry - 4:.1f}" '
                f'fill="none" stroke="{stroke}" stroke-width="1.4" />'
            )

        label = html.escape(format_global_state(node))
        parts.append(
            f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle" '
            f'font-family="monospace" font-size="11" font-weight="600" '
            f'fill="{text_color}">{label}</text>'
        )
        if is_dead:
            parts.append(
                f'<text x="{x:.1f}" y="{y + ry + 13:.1f}" text-anchor="middle" '
                'font-family="sans-serif" font-size="10" font-weight="700" '
                'fill="#dc2626">DEADLOCK</text>'
            )
        elif is_unreach:
            parts.append(
                f'<text x="{x:.1f}" y="{y + ry + 13:.1f}" text-anchor="middle" '
                'font-family="sans-serif" font-size="10" '
                'fill="#64748b">unreachable</text>'
            )

    parts.append("</svg>")
    return "".join(parts)


def render_product_matplotlib(
    product_automaton: ProductAutomaton,
    transition_graph: Dict[GlobalState, List[ProductTransition]],
    report: VerificationReport,
    include_unreachable: bool = True,
) -> object:
    """Optional NetworkX + Matplotlib renderer if both packages are installed."""
    import matplotlib.pyplot as plt
    import networkx as nx

    graph = nx.DiGraph()
    reachable = set(report.reachable_states)
    unreachable = set(report.unreachable_states) if include_unreachable else set()
    deadlocks = set(report.deadlock_states)

    for state in sorted(reachable | unreachable, key=format_global_state):
        graph.add_node(format_global_state(state), raw=state)

    edge_labels: Dict[Tuple[str, str], str] = {}
    for src, transitions in transition_graph.items():
        for edge in transitions:
            u = format_global_state(src)
            v = format_global_state(edge.next_state)
            lbl = f"P{edge.participant_index}:{edge.symbol}"
            edge_labels[(u, v)] = f"{edge_labels[(u, v)]}, {lbl}" if (u, v) in edge_labels else lbl
            graph.add_edge(u, v)

    fig, ax = plt.subplots(figsize=(9, 5))
    pos = nx.spring_layout(graph, seed=42)
    colors = []
    for _, attrs in graph.nodes(data=True):
        raw = attrs["raw"]
        if raw in deadlocks:
            colors.append("#fca5a5")
        elif raw in unreachable:
            colors.append("#e2e8f0")
        elif product_automaton.is_accepting(raw):
            colors.append("#86efac")
        else:
            colors.append("#93c5fd")

    nx.draw_networkx_nodes(graph, pos, node_color=colors, node_size=1400, ax=ax)
    nx.draw_networkx_labels(graph, pos, font_size=8, ax=ax)
    nx.draw_networkx_edges(graph, pos, arrows=True, ax=ax)
    nx.draw_networkx_edge_labels(graph, pos, edge_labels=edge_labels, font_size=7, ax=ax)
    ax.axis("off")
    return fig
