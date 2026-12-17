"""Playbook boards: the AI caller's suggested starting spot for each player, on the map radar.

Spots come from playbook.json (the calls on the Caller page). Positions are never guessed:
each place is the median spot where players actually stood in that named area in our games
(maps/places.json), turned into radar pixels with the game's own calibration."""
from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path

from .deathmaps import CT_COLOUR, T_COLOUR, MAPS_DIR, _calibration

PKG = Path(__file__).resolve().parent
SIDE_NAMES = {"CT": "CT setup", "T": "T setup"}


def _load(name: str) -> dict:
    path = PKG / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def place_label(place: str) -> str:
    """'BombsiteA' -> 'A site', 'TopofMid' -> 'Top of Mid'."""
    m = re.fullmatch(r"Bombsite([AB])", place)
    if m:
        return f"{m.group(1)} site"
    words = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", place)
    return words.replace(" of ", " of ").replace("Topof", "Top of")



def _crop(mp: str) -> tuple[int, int, int, int]:
    """The part of the 1024 radar we play on, as an SVG viewBox: the spread of every named
    place where we stood in our games, with a margin so the edges of the map still show."""
    cal = _calibration().get(mp)
    places = _load("maps/places.json").get(mp, {})
    if not cal or not places:
        return (0, 0, 1024, 1024)
    pts = [((x - cal["pos_x"]) / cal["scale"], (cal["pos_y"] - y) / cal["scale"]) for x, y, _z, _n in places.values()]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    pad = 110
    x0, y0 = max(0, min(xs) - pad), max(0, min(ys) - pad)
    x1, y1 = min(1024, max(xs) + pad), min(1024, max(ys) + pad)
    return (int(x0), int(y0), int(x1 - x0), int(y1 - y0))


def _board(mp: str, side: str, spots: dict, roster: dict, base: str) -> str:
    cal = _calibration().get(mp)
    places = _load("maps/places.json").get(mp, {})
    if not cal:
        return ""
    colour = CT_COLOUR if side == "CT" else T_COLOUR
    by_place: dict[str, list[str]] = {}
    for slug, place in spots.items():
        if place in places:
            by_place.setdefault(place, []).append(slug)
    marks, legend = [], []
    for place, slugs in by_place.items():
        x, y, _z, _n = places[place]
        px, py = (x - cal["pos_x"]) / cal["scale"], (cal["pos_y"] - y) / cal["scale"]
        for i, slug in enumerate(slugs):
            dx = (i - (len(slugs) - 1) / 2) * 84
            cx, cy = px + dx, py
            ty = cy + 62 if i % 2 == 0 else cy - 44
            name = roster.get(slug, slug)
            marks.append(
                f'<g><circle cx="{cx:.0f}" cy="{cy:.0f}" r="34" fill="#070B0F" stroke="{colour}" stroke-width="6"/>'
                f'<image href="{base}assets/player-{slug}-small.png" x="{cx - 28:.0f}" y="{cy - 28:.0f}" width="56" height="56"/>'
                f'<text x="{cx:.0f}" y="{ty:.0f}" text-anchor="middle" class="pbname">{escape(name)}</text></g>')
        low = cal.get("lower_below_z")
        where = place_label(place) + (" (lower level)" if low is not None and places[place][2] < low else "")
        legend.append(f"<li><b>{escape(', '.join(roster.get(s, s) for s in slugs))}:</b> {escape(where)}</li>")
    vx, vy, vw, vh = _crop(mp)
    return (f'<figure class="pboard"><svg viewBox="{vx} {vy} {vw} {vh}" role="img" '
            f'aria-label="{escape(SIDE_NAMES[side])}"><image href="{base}assets/maps/{mp}.png" width="1024" height="1024"/>'
            f'{"".join(marks)}</svg><figcaption><span class="dot {side.lower()}"></span> {SIDE_NAMES[side]}'
            f'<ul>{"".join(legend)}</ul></figcaption></figure>')


def boards_html(mp: str, roster_list: list[dict], base: str = "") -> str:
    setups = _load("playbook.json").get(mp)
    if not setups:
        return ""
    roster = {p["slug"]: p["name"] for p in roster_list}
    figs = [_board(mp, side, setups[side], roster, base) for side in ("CT", "T") if side in setups]
    return f'<div class="pboards">{"".join(figs)}</div>'
