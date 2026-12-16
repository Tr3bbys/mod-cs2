"""Inline SVG charts and the round strip. Colours checked with the dataviz validator (dark mode)."""

from html import escape

# Palette (dark), matching the MOD logo theme in style.css. T gold and CT blue pass the dataviz validator on BG
# (lightness band, chroma, colour-blind separation, 3:1 mark contrast).
BG = "#070B0F"
SURFACE = "#0E151C"
TEXT = "#E6EDF3"
MUTED = "#9AA7B4"
ACCENT = "#2FD8F0"
T_GOLD = "#E0A23A"
CT_BLUE = "#4C9BFF"
GRID = "#1E2A33"


def trend_chart(points: list[tuple[str, float]], label: str, y_max: float | None = None,
                color: str = ACCENT) -> str:
    """One-series line chart, one point per match. No legend (single series)."""
    w, h, left, right, top, bottom = 640, 220, 40, 12, 14, 34
    pw, ph = w - left - right, h - top - bottom
    vals = [v for _, v in points if v is not None]
    hi = y_max if y_max is not None else (max(vals) * 1.15 if vals else 1)
    hi = hi or 1
    n = len(points)

    def x(i):
        return left + (pw * i / (n - 1) if n > 1 else pw / 2)

    def y(v):
        return top + ph - ph * v / hi

    parts = [f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" '
             f'aria-label="{escape(label)} by match, oldest to newest">']
    for frac in (0, 0.5, 1):
        gy = top + ph - ph * frac
        parts.append(f'<line x1="{left}" x2="{w - right}" y1="{gy:.1f}" y2="{gy:.1f}" '
                     f'stroke="{GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{left - 6}" y="{gy + 4:.1f}" text-anchor="end" '
                     f'class="axis">{hi * frac:.0f}</text>')
    coords = [(x(i), y(v)) for i, (_, v) in enumerate(points) if v is not None]
    if len(coords) > 1:
        path = " ".join(f"{cx:.1f},{cy:.1f}" for cx, cy in coords)
        parts.append(f'<polyline points="{path}" fill="none" stroke="{color}" '
                     f'stroke-width="2" stroke-linejoin="round"/>')
    for i, (name, v) in enumerate(points):
        # Long names crowd the axis: show just the match number when the name starts with one.
        tick = name.split(":")[0].replace("Match ", "") if name.startswith("Match ") else name
        parts.append(f'<text x="{x(i):.1f}" y="{h - 12}" text-anchor="middle" '
                     f'class="axis">{escape(tick)}</text>')
        if v is None:
            continue
        # Large invisible hit target with the tooltip, then the visible marker.
        parts.append(f'<g class="pt"><title>{escape(name) if name.startswith("Match ") else f"Match {i + 1} ({escape(name)})"}: '
                     f'{escape(label)} {v:g}</title>'
                     f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="5" fill="{color}" '
                     f'stroke="{BG}" stroke-width="2"/>'
                     f'<rect x="{x(i) - 14:.1f}" y="{top}" width="28" height="{ph}" '
                     f'fill="transparent"/></g>')
    parts.append("</svg>")
    return "".join(parts)


def round_strip(rounds: list[dict]) -> str:
    """One cell per round: gold for T, blue for CT; filled if won, outline if lost."""
    cells = []
    for r in rounds:
        side = r["side"].lower()
        res = "won" if r["won"] else "lost"
        tip = f'R{r["round"]} {r["side"]} {res}, {r["team_buy"]} vs {r["enemy_buy"]}'
        cells.append(f'<span class="cell {side} {res}" title="{escape(tip)}" tabindex="0">'
                     f'<span class="rn">{r["round"]}</span></span>')
    return ('<div class="strip" role="list" aria-label="Rounds: gold T side, blue CT side; '
            'filled won, outline lost">' + "".join(cells) + "</div>")
