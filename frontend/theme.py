"""Shared look-and-feel: palette, CSS and small HTML component helpers."""
from __future__ import annotations

import html
from typing import Dict, Iterable, List, Optional

import streamlit as st

# ---- Palette ---------------------------------------------------------------
NAVY = "#0A1128"
PANEL = "#111B3A"
PANEL_2 = "#16224A"
BORDER = "#243461"
TEXT = "#E6ECFF"
MUTED = "#8D9BC7"
ACCENT = "#3B82F6"
PASS = "#22C55E"
WARN = "#F59E0B"
FAIL = "#EF4444"
CYAN = "#06B6D4"
SLATE = "#94A3B8"

STATUS_COLOR = {"PASS": PASS, "WARNING": WARN, "FAIL": FAIL}
TONE_COLOR = {"info": ACCENT, "pass": PASS, "warn": WARN, "fail": FAIL, "muted": SLATE, "cyan": CYAN}
LEVEL_COLOR = {"info": ACCENT, "success": PASS, "warning": WARN, "error": FAIL}


def _stretch() -> Dict[str, object]:
    """Streamlit renamed use_container_width -> width='stretch' in 1.50."""
    try:
        major, minor = (int(p) for p in st.__version__.split(".")[:2])
    except Exception:
        return {"use_container_width": True}
    return {"width": "stretch"} if (major, minor) >= (1, 50) else {"use_container_width": True}


STRETCH = _stretch()

CSS = f"""
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
.stApp {{ background:{NAVY}; color:{TEXT}; font-family:'Inter','Segoe UI',system-ui,-apple-system,sans-serif; }}
.block-container {{ padding-top:1.6rem; padding-bottom:3rem; max-width:1400px; }}
footer {{ visibility:hidden; }}
[data-testid="stSidebar"] {{ background:#0D1633; border-right:1px solid {BORDER}; }}
h1,h2,h3,h4 {{ color:{TEXT}; letter-spacing:-0.01em; }}
hr {{ border-color:{BORDER}; }}

.pg-brand {{ display:flex; align-items:center; gap:10px; margin:2px 0 14px 0; }}
.pg-logo {{ width:30px; height:30px; border-radius:8px; background:{ACCENT}; display:flex; align-items:center;
  justify-content:center; color:#fff; font-weight:700; }}
.pg-brand-name {{ font-size:1.15rem; font-weight:700; }}
.pg-brand-sub {{ color:{MUTED}; font-size:.75rem; margin-top:-2px; }}

.pg-hero {{ display:flex; justify-content:space-between; align-items:flex-start; gap:16px; flex-wrap:wrap; margin-bottom:14px; }}
.pg-title {{ font-size:2rem; font-weight:700; letter-spacing:-0.02em; line-height:1.15; }}
.pg-sub {{ color:{MUTED}; font-size:.95rem; margin-top:4px; max-width:720px; }}
.pg-page-title {{ font-size:1.6rem; font-weight:700; letter-spacing:-0.02em; margin-bottom:2px; }}
.pg-page-sub {{ color:{MUTED}; font-size:.92rem; margin-bottom:16px; }}

.pg-card {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:10px; padding:16px 18px; margin-bottom:14px; }}
.pg-card h4 {{ margin:0 0 10px 0; font-size:1rem; }}

.pg-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:14px; margin:6px 0 18px 0; }}
.pg-metric {{ background:{PANEL}; border:1px solid {BORDER}; border-left:4px solid var(--tone); border-radius:10px; padding:14px 16px; }}
.pg-metric .label {{ color:{MUTED}; font-size:.82rem; }}
.pg-metric .value {{ font-size:2rem; font-weight:700; line-height:1.2; }}
.pg-metric .caption {{ color:{MUTED}; font-size:.78rem; margin-top:2px; }}

.pg-pill {{ display:inline-flex; align-items:center; gap:7px; padding:3px 12px; border-radius:999px; font-size:.82rem;
  font-weight:600; border:1px solid var(--tone); background:color-mix(in srgb, var(--tone) 16%, transparent); color:{TEXT}; }}
.pg-dot {{ width:8px; height:8px; border-radius:50%; background:var(--tone); display:inline-block; }}

.pg-banner {{ background:{PANEL}; border:1px solid {BORDER}; border-left:5px solid var(--tone); border-radius:10px;
  padding:14px 18px; margin-bottom:16px; }}
.pg-banner .head {{ font-size:1.1rem; font-weight:700; display:flex; align-items:center; gap:10px; }}
.pg-banner .body {{ color:{MUTED}; font-size:.9rem; margin-top:4px; }}

.pg-checks {{ width:100%; border-collapse:collapse; font-size:.9rem; }}
.pg-checks td {{ padding:9px 6px; border-bottom:1px solid {BORDER}; vertical-align:middle; }}
.pg-checks tr:last-child td {{ border-bottom:none; }}
.pg-checks td.detail {{ color:{MUTED}; }}

.pg-kv {{ width:100%; border-collapse:collapse; font-size:.9rem; }}
.pg-kv td {{ padding:7px 4px; border-bottom:1px solid {BORDER}; }}
.pg-kv td:first-child {{ color:{MUTED}; }}
.pg-kv td:last-child {{ text-align:right; font-weight:600; }}
.pg-kv tr:last-child td {{ border-bottom:none; }}

.pg-chips {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px; }}
.pg-chip {{ background:{PANEL_2}; border:1px solid {BORDER}; border-radius:6px; padding:2px 8px;
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-size:.78rem; }}
.pg-arrow {{ color:{MUTED}; }}

.pg-steps {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(125px,1fr)); gap:8px; margin:6px 0 14px 0; }}
.pg-step {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:8px; padding:10px 12px; color:{MUTED}; font-size:.82rem; }}
.pg-step .n {{ font-size:.72rem; }}
.pg-step.done {{ color:{TEXT}; border-color:var(--tone); }}
.pg-step.active {{ color:{TEXT}; border:2px solid var(--tone); background:color-mix(in srgb, var(--tone) 16%, {PANEL}); font-weight:600; }}
.pg-step.skipped {{ opacity:.45; border-style:dashed; }}

.pg-event {{ background:{PANEL}; border:1px solid {BORDER}; border-left:5px solid var(--tone); border-radius:10px;
  padding:12px 16px; margin-bottom:12px; }}
.pg-event .title {{ font-weight:700; }}
.pg-event .meta {{ color:{MUTED}; font-size:.85rem; margin-top:3px; }}

.pg-empty {{ background:{PANEL}; border:1px dashed {BORDER}; border-radius:10px; padding:28px; text-align:center; color:{MUTED}; }}

div.stButton > button[kind="primary"] {{ font-size:1.05rem; font-weight:600; padding:0.7rem 1rem; }}
@media (prefers-reduced-motion: reduce) {{ * {{ transition:none !important; animation:none !important; }} }}
"""


def inject_css() -> None:
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)


def html_block(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def esc(value: object) -> str:
    return html.escape(str(value))


# ---- Components --------------------------------------------------------------
def page_header(title: str, subtitle: str = "") -> None:
    html_block(f'<div class="pg-page-title">{esc(title)}</div><div class="pg-page-sub">{esc(subtitle)}</div>')


def status_pill(status: str, label: Optional[str] = None) -> str:
    color = STATUS_COLOR.get(status, SLATE)
    return f'<span class="pg-pill" style="--tone:{color}"><span class="pg-dot"></span>{esc(label or status)}</span>'


def tone_pill(text: str, tone: str) -> str:
    color = TONE_COLOR.get(tone, SLATE)
    return f'<span class="pg-pill" style="--tone:{color}"><span class="pg-dot"></span>{esc(text)}</span>'


def metric_cards(cards: Iterable[Dict[str, object]]) -> None:
    items = []
    for c in cards:
        color = TONE_COLOR.get(str(c.get("tone", "info")), ACCENT)
        caption = f'<div class="caption">{esc(c["caption"])}</div>' if c.get("caption") else ""
        items.append(f'<div class="pg-metric" style="--tone:{color}"><div class="label">{esc(c["label"])}</div>'
                     f'<div class="value">{esc(c["value"])}</div>{caption}</div>')
    html_block(f'<div class="pg-grid">{"".join(items)}</div>')


def status_banner(status: str, headline: str, detail: str = "") -> None:
    color = STATUS_COLOR.get(status, SLATE)
    body = f'<div class="body">{esc(detail)}</div>' if detail else ""
    html_block(f'<div class="pg-banner" style="--tone:{color}"><div class="head">{status_pill(status)}'
               f'<span>{esc(headline)}</span></div>{body}</div>')


def path_chips(path: List[str]) -> str:
    if not path:
        return '<span class="pg-arrow">no path supplied</span>'
    parts = [f'<span class="pg-chip">{esc(p)}</span>' for p in path]
    return '<div class="pg-chips">' + '<span class="pg-arrow">&rarr;</span>'.join(parts) + "</div>"


def empty_state(message: str) -> None:
    html_block(f'<div class="pg-empty">{esc(message)}</div>')


def show_df(df, **kwargs) -> None:
    """st.dataframe with full width and no index, across Streamlit versions."""
    st.dataframe(df, hide_index=True, **STRETCH, **kwargs)


def style_dark_axes(fig, ax) -> None:
    fig.patch.set_facecolor(PANEL)
    ax.set_facecolor(PANEL)
    for spine in ax.spines.values():
        spine.set_color(BORDER)
    ax.tick_params(colors=MUTED)
    ax.xaxis.label.set_color(MUTED)
    ax.yaxis.label.set_color(MUTED)
