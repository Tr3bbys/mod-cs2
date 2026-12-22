"""Inline SVG charts and the round strip. Colours checked with the dataviz validator (dark mode)."""

from html import escape

# Palette (dark), matching the MOD logo theme in style.css. T gold and CT blue pass the dataviz validator on BG
# (lightness band, chroma, colour-blind separation, 3:1 mark contrast).
BG = "#120C06"
SURFACE = "#22180E"
TEXT = "#F3E7CF"
MUTED = "#C7B391"
ACCENT = "#5CC2B5"  # Dust2 door green-blue, so it stands apart from the gold goal line
T_GOLD = "#E0A23A"
CT_BLUE = "#4C9BFF"
GRID = "#3A2A18"
SOLO_PURPLE = "#B39DDB"
FACEIT_PINK = "#F06292"
# Match type colours: all five of us, two to four of us, one of us on his own.
TYPE_COLOURS = {"MOD": ACCENT, "Part MOD": T_GOLD, "Solo": SOLO_PURPLE, "FACEIT": FACEIT_PINK}


def trend_fit(points: list[tuple[str, float]]) -> tuple[float, float] | None:
    """Straight best-fit line through the games played: its value at the first and the last game."""
    xy = [(i, v) for i, (_, v) in enumerate(points) if v is not None]
    if len(xy) < 3:
        return None
    n = len(xy)
    mx, my = sum(i for i, _ in xy) / n, sum(v for _, v in xy) / n
    sxx = sum((i - mx) ** 2 for i, _ in xy)
    slope = sum((i - mx) * (v - my) for i, v in xy) / sxx if sxx else 0.0
    first, last = xy[0][0], xy[-1][0]
    return my + slope * (first - mx), my + slope * (last - mx)


def trend_chart(points: list[tuple[str, float]], label: str, y_max: float | None = None,
                color: str = ACCENT, trend: bool = False, goal: float | None = None,
                y_min: float = 0, point_colours: list[str] | None = None, invert: bool = False) -> str:
    """Line chart, one point per match. With trend, a dashed straight best-fit line is added."""
    w, h, left, right, top, bottom = 640, 220, (52 if (y_max or 0) >= 1000 else 40), 12, 14, 34
    pw, ph = w - left - right, h - top - bottom
    vals = [v for _, v in points if v is not None]
    hi = y_max if y_max is not None else (max(vals) * 1.15 if vals else 1)
    hi = hi or 1
    n = len(points)

    def x(i):
        return left + (pw * i / (n - 1) if n > 1 else pw / 2)

    lo = y_min if y_min < hi else 0

    def y(v):
        frac = (v - lo) / (hi - lo)
        return top + (ph * frac if invert else ph - ph * frac)

    parts = [f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" '
             f'aria-label="{escape(label)} by match, oldest to newest">']
    for frac in (0, 0.5, 1):
        gy = top + ph - ph * frac
        parts.append(f'<line x1="{left}" x2="{w - right}" y1="{gy:.1f}" y2="{gy:.1f}" '
                     f'stroke="{GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{left - 6}" y="{gy + 4:.1f}" text-anchor="end" '
                     f'class="axis">{(hi - (hi - lo) * frac) if invert else (lo + (hi - lo) * frac):,.0f}</text>')
    coords = [(x(i), y(v)) for i, (_, v) in enumerate(points) if v is not None]
    if len(coords) > 1:
        path = " ".join(f"{cx:.1f},{cy:.1f}" for cx, cy in coords)
        parts.append(f'<polyline points="{path}" fill="none" stroke="{color}" '
                     f'stroke-width="2" stroke-linejoin="round"/>')
    if goal is not None:
        gy = y(goal)
        parts.append(f'<line x1="{left}" x2="{w - right}" y1="{gy:.1f}" y2="{gy:.1f}" stroke="{T_GOLD}" '
                     f'stroke-width="2" stroke-dasharray="7 5"/>'
                     f'<text x="{left + 6}" y="{gy - 6:.1f}" text-anchor="start" class="axis" fill="{T_GOLD}">'
                     f'Goal {goal:,.0f}</text>')
    fit = trend_fit(points) if trend else None
    if fit:
        idx = [i for i, (_, v) in enumerate(points) if v is not None]
        parts.append(f'<line x1="{x(idx[0]):.1f}" y1="{y(fit[0]):.1f}" x2="{x(idx[-1]):.1f}" y2="{y(fit[1]):.1f}" '
                     f'stroke="{TEXT}" stroke-width="2" stroke-dasharray="7 5" opacity="0.85"/>')
    for i, (name, v) in enumerate(points):
        # Long names crowd the axis: show just the match number when the name starts with one.
        # Team games show their match number; solo and FACEIT games show S or F.
        tick = (name.split(":")[0].replace("Match ", "") if name.startswith("Match ")
                else name[:1] if ":" in name else name)
        parts.append(f'<text x="{x(i):.1f}" y="{h - 12}" text-anchor="middle" '
                     f'class="axis">{escape(tick)}</text>')
        if v is None:
            continue
        # Large invisible hit target with the tooltip, then the visible marker.
        parts.append(f'<g class="pt"><title>{escape(name) if ":" in name else f"Match {i + 1} ({escape(name)})"}: '
                     f'{escape(label)} {v:g}</title>'
                     f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="7" fill="{point_colours[i] if point_colours else color}" '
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


def hbar_chart(bars: list[tuple], avg: float | None, max_val: float,
               color: str, fmt, label: str) -> str:
    """One horizontal bar per player (name, value, tooltip, guide only), value at the bar end, and a
    dashed line for the team average. Bars start at zero; the value label sits in text ink."""
    w, row, left, right, top = 480, 30, 96, 110, 24
    h = top + row * len(bars) + 8
    pw = w - left - right
    max_val = max_val or 1

    def x(v):
        return left + pw * max(0.0, min(v, max_val)) / max_val

    parts = [f'<svg class="chart hbar" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(label)}">']
    for frac in (0, 0.5, 1):
        gx = left + pw * frac
        parts.append(f'<line x1="{gx:.1f}" x2="{gx:.1f}" y1="{top - 6}" y2="{h - 6}" stroke="{GRID}" stroke-width="1"/>')
    labels = []
    for i, (name, v, tip, guide, *img) in enumerate(bars):
        cy = top + row * i + row / 2
        src = img[0] if img else None
        if src:
            parts.append(f'<image href="{escape(src)}" x="{left - 30}" y="{cy - 11:.1f}" width="22" height="22"/>')
        parts.append(f'<text x="{left - (36 if src else 10)}" y="{cy + 4:.1f}" text-anchor="end" class="axis" '
                     f'fill="{TEXT}">{escape(name)}</text>')
        if v is None:
            parts.append(f'<text x="{left + 6}" y="{cy + 4:.1f}" class="axis">no data</text>')
            continue
        bw = max(x(v) - left, 2)
        parts.append(f'<g class="pt"><title>{escape(tip)}</title>'
                     f'<rect x="{left}" y="{cy - 9:.1f}" width="{bw:.1f}" height="18" rx="4" fill="{color}"'
                     f'{" opacity=\"0.55\"" if guide else ""}/>'
                     f'<rect x="{left}" y="{cy - row / 2:.1f}" width="{pw}" height="{row}" fill="transparent"/></g>')
        halo = f'style="paint-order:stroke;stroke:{SURFACE};stroke-width:4px"'
        labels.append(f'<text x="{left + bw + 6:.1f}" y="{cy + 4:.1f}" class="axis" fill="{TEXT}" {halo}>'
                      f'{escape(fmt(v))}{" (guide only)" if guide else ""}</text>')
    if avg is not None:
        ax = x(avg)
        parts.append(f'<line x1="{ax:.1f}" x2="{ax:.1f}" y1="{top - 10}" y2="{h - 4}" stroke="{TEXT}" '
                     f'stroke-width="2" stroke-dasharray="5 4" opacity="0.85"/>'
                     f'<text x="{ax:.1f}" y="{top - 12}" text-anchor="middle" class="axis" fill="{TEXT}">'
                     f'MOD average {escape(fmt(avg))}</text>')
    parts += labels
    parts.append("</svg>")
    return "".join(parts)
