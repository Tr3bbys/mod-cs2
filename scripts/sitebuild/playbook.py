"""Playbook boards: the AI caller's suggested starting spot for each player, on the map radar.

Spots come from reports/site/playbook.json (the calls on the Caller page). Positions are never guessed:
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


# Team-only sources (the caller's notes and playbook) live in the git-ignored reports folder,
# so they never reach the public repo. The built pages that use them are locked.
PRIVATE = PKG.parents[1] / "reports" / "site"


def _load(name: str, private: bool = False) -> dict:
    if private:
        return json.loads((PRIVATE / name).read_text(encoding="utf-8"))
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
            dx = (i - (len(slugs) - 1) / 2) * 60
            cx, cy = px + dx, py
            ty = cy + 48 if i % 2 == 0 else cy - 32
            name = roster.get(slug, slug)
            marks.append(
                f'<g data-slug="{slug}"><circle cx="{cx:.0f}" cy="{cy:.0f}" r="24" fill="#AEB4BD" stroke="{colour}" stroke-width="5"/>'
                f'<image href="{base}assets/shirts/{slug}-small.webp" x="{cx - 19:.0f}" y="{cy - 19:.0f}" width="38" height="38"/>'
                f'<text x="{cx:.0f}" y="{ty:.0f}" text-anchor="middle" class="pbname">{escape(name)}</text></g>')
        low = cal.get("lower_below_z")
        where = place_label(place) + (" (lower level)" if low is not None and places[place][2] < low else "")
        legend.append(f"<li><b>{escape(', '.join(roster.get(s, s) for s in slugs))}:</b> {escape(where)}</li>")
    vx, vy, vw, vh = _crop(mp)
    return (f'<figure class="pboard" data-side="{side}"><div class="pzoom"><button type="button" data-z="in" aria-label="Zoom in">+</button>'
            f'<button type="button" data-z="out" aria-label="Zoom out">&minus;</button>'
            f'<button type="button" data-z="reset">Reset</button></div>'
            f'<svg viewBox="{vx} {vy} {vw} {vh}" data-home="{vx} {vy} {vw} {vh}" role="img" '
            f'aria-label="{escape(SIDE_NAMES[side])}"><image href="{base}assets/maps/{mp}.png" width="1024" height="1024"/>'
            f'{"".join(marks)}</svg><figcaption><span class="dot {side.lower()}"></span> {SIDE_NAMES[side]}'
            f'<ul>{"".join(legend)}</ul></figcaption></figure>')


def boards_html(mp: str, roster_list: list[dict], base: str = "") -> str:
    setups = _load("playbook.json", private=True).get(mp)
    if not setups:
        return ""
    roster = {p["slug"]: p["name"] for p in roster_list}
    figs = [_board(mp, side, setups[side], roster, base) for side in ("CT", "T") if side in setups]
    return f'<div class="pboards">{"".join(figs)}</div>'


# Zoom buttons and drag to move for the boards. Zoom changes the SVG viewBox, so the map stays sharp.
ZOOM_SCRIPT = """<script>
document.querySelectorAll('.pboard').forEach(function (fig) {
  var svg = fig.querySelector('svg'), home = svg.dataset.home.split(' ').map(Number);
  var v = home.slice(), drag = null;
  function set() { svg.setAttribute('viewBox', v.join(' ')); svg.classList.toggle('zoomed', v[2] < home[2] - 1); }
  function zoom(f) {
    var cx = v[0] + v[2] / 2, cy = v[1] + v[3] / 2;
    var w = Math.min(home[2], Math.max(home[2] / 6, v[2] * f)), h = w * home[3] / home[2];
    v = [cx - w / 2, cy - h / 2, w, h]; clamp(); set();
  }
  function clamp() {
    v[0] = Math.min(Math.max(v[0], home[0]), home[0] + home[2] - v[2]);
    v[1] = Math.min(Math.max(v[1], home[1]), home[1] + home[3] - v[3]);
  }
  fig.querySelectorAll('button').forEach(function (b) {
    b.addEventListener('click', function () {
      if (b.dataset.z === 'in') zoom(0.7); else if (b.dataset.z === 'out') zoom(1 / 0.7);
      else { v = home.slice(); set(); }
    });
  });
  // Only start dragging once the pointer has really moved, so a tap still reaches the player or spot under it.
  var start = null, moved = false;
  svg.addEventListener('pointerdown', function (e) { start = drag = [e.clientX, e.clientY]; moved = false; });
  svg.addEventListener('pointermove', function (e) {
    if (!drag) return;
    if (!moved) {
      if (Math.abs(e.clientX - start[0]) + Math.abs(e.clientY - start[1]) < 8 || v[2] >= home[2] - 1) return;
      moved = true; svg.setPointerCapture(e.pointerId);
    }
    var k = v[2] / svg.getBoundingClientRect().width;
    v[0] -= (e.clientX - drag[0]) * k; v[1] -= (e.clientY - drag[1]) * k;
    drag = [e.clientX, e.clientY]; clamp(); set();
  });
  ['pointerup', 'pointercancel'].forEach(function (t) { svg.addEventListener(t, function () { drag = null; }); });
  svg.addEventListener('click', function (e) { if (moved) { e.stopPropagation(); e.preventDefault(); moved = false; } }, true);
});
</script>"""
