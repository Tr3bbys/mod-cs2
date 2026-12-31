"""The rare home page intro (Treb, 24 Dec 2026). About one play in ten, in place of MOD WIN:
SandZ hides in a bush while a CT shoots his four teammates, walks out whistling with his P90,
sprays at the CT's back, misses every bullet, and gets shot. The other team win.

Original flat drawings, no game art. The guns are CS2-style outlines from intro.GUNS. The CT has no
name. Timings live in style.css under ".boom.go.bush"; the intro script picks the mode."""
from __future__ import annotations

import re
from html import escape

from . import octagon

CAMPER = "sandz"
BUSH_CHANCE = 0.1   # share of intro plays that are this one
KILL_TIMES = (1.0, 1.7, 2.4, 3.1)   # seconds: the CT shoots the four
CAMPER_DIES = 7.6
MATE_X = (370, 450, 530, 610)
SPRAY = (  # (start, end x, end y): every one misses, over the CT's head or into the floor
    (6.3, 1000, 190), (6.4, 880, 343), (6.5, 1000, 170), (6.6, 990, 150), (6.7, 858, 344),
    (6.8, 1000, 200), (6.9, 965, 140), (7.0, 892, 342), (7.1, 1000, 180), (7.2, 985, 160))
PUFFS = ((6.42, 880, 341, 5), (6.72, 858, 342, 6), (7.02, 892, 340, 5), (6.62, 988, 152, 5), (6.92, 963, 142, 5))


def _path(weapon: str) -> str:
    from . import intro   # intro imports this module, so look it up when needed
    return re.search(r' d="([^"]+)"', intro.GUNS[weapon][1]).group(1)


def _name(p: dict) -> str:
    return p["name"].replace("\u272a", "").strip()


def _tag(p: dict, x: float = 0, y: float = -90, anchor: str = "middle") -> str:
    """Treb, 31 Dec: a player's name over his head; put it inside the group that moves and falls with him."""
    return f'<text class="xnm" x="{x}" y="{y}" text-anchor="{anchor}">{escape(_name(p))}</text>'


def _symbols(prefix: str = "bg") -> str:
    return "".join(
        f'<symbol id="{prefix}-{key}" viewBox="{box}"><path fill="currentColor" fill-rule="evenodd" d="{_path(w)}"/></symbol>'
        for key, w, box in (("ak", "ak47", "0 0 120 40"), ("m4", "m4a4", "0 0 120 40"), ("p90", "p90", "0 0 100 40")))


# A T (origin at the feet, facing right) and the CT: simple shapes, no faces.
_T_BODY = ('<rect x="-9" y="-30" width="7" height="30" rx="2" fill="#2a2a2a"/>'
           '<rect x="2" y="-30" width="7" height="30" rx="2" fill="#2a2a2a"/>'
           '<rect x="-11" y="-63" width="22" height="35" rx="5" fill="currentColor"/>'
           '<circle cx="0" cy="-74" r="11" fill="#c9a27e"/>'
           '<rect x="-11" y="-80" width="22" height="5" rx="2" fill="currentColor"/>')
_CT_BODY = ('<rect x="-9" y="-30" width="7" height="30" rx="2" fill="#2b3440"/>'
            '<rect x="2" y="-30" width="7" height="30" rx="2" fill="#2b3440"/>'
            '<rect x="-12" y="-64" width="24" height="36" rx="5" fill="#5f7891"/>'
            '<rect x="-12" y="-56" width="24" height="12" fill="#465b70"/>'
            '<circle cx="0" cy="-75" r="11" fill="#c9a27e"/>'
            '<path d="M-12 -76a12 12 0 0 1 24 0z" fill="#3d4b5a"/>'
            '<rect x="3" y="-77" width="9" height="3" fill="#111"/>')
_FLASH = '<polygon class="bgunflash{cls}" points="{p}" fill="#ffd24a"/>'
_BUSH = ('<ellipse cx="160" cy="320" rx="95" ry="36" fill="#1f5a22"/>'
         '<circle cx="110" cy="300" r="34" fill="#2a7a2e"/><circle cx="160" cy="285" r="42" fill="#2f8a33"/>'
         '<circle cx="212" cy="300" r="34" fill="#27702a"/><circle cx="140" cy="270" r="22" fill="#38a03c"/>'
         '<circle cx="186" cy="274" r="20" fill="#33953a"/><circle cx="130" cy="318" r="22" fill="#24692a"/>'
         '<circle cx="196" cy="320" r="24" fill="#24692a"/>')
_EYES = ('<ellipse cx="158" cy="262" rx="6" ry="5" fill="#fff"/><ellipse cx="174" cy="262" rx="6" ry="5" fill="#fff"/>'
         '<g class="bpupils"><circle cx="158" cy="263" r="2.4" fill="#111"/><circle cx="174" cy="263" r="2.4" fill="#111"/></g>'
         '<g class="blids"><rect x="151" y="256" width="14" height="11" rx="4" fill="#2f8a33"/>'
         '<rect x="167" y="256" width="14" height="11" rx="4" fill="#2f8a33"/></g>')
# Treb, 31 Dec: SandZ, from the bush, as the team heads off
MEET = "I'll meet you there"
_MEET = ('<g class="bmeet"><rect x="70" y="140" width="220" height="38" rx="12" fill="#FFF"/>'
         '<path d="M160 177l14 34 4 -34z" fill="#FFF"/>'
         '<text x="180" y="166" text-anchor="middle">' + MEET.replace("'", "&#39;") + '</text></g>')
_BUSH_SCALE = 'transform="translate(160 340) scale(1.45) translate(-160 -340)"'


def _line(t: float, x1, y1, x2, y2, width=2.0) -> str:
    return (f'<line class="bflash" style="--t:{t}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
            f'stroke="#ffe9a0" stroke-width="{width}"/>')


def scene_html(roster: list[dict]) -> str:
    camper = next((p for p in roster if p["slug"] == CAMPER), None)
    mates = [p for p in roster if p["slug"] != CAMPER][:4]
    if camper is None or len(mates) < 4:
        return ""
    held = 'class="bheld" href="#bg-{g}" x="{x}" y="{y}" width="{w}" height="{h}"'
    mate_svg = "".join(
        f'<g class="bmate pc-{escape(p["slug"])}" transform="translate({x} 340) scale(1.35)" style="--t:{t}">'
        f'<g class="bfall"><g class="bcol">{_T_BODY}</g><use {held.format(g="ak", x=-8, y=-66, w=54, h=18)}/>{_tag(p)}</g></g>'
        for p, x, t in zip(mates, MATE_X, KILL_TIMES))
    notes = "".join(f'<text x="{x}" y="{y}" style="--t:{t}">{ch}</text>'
                    for x, y, t, ch in ((10, -92, 4.8, "&#9834;"), (18, -96, 5.2, "&#9835;"),
                                        (8, -90, 5.6, "&#9834;"), (16, -94, 6.0, "&#9835;")))
    camper_svg = (
        f'<g class="bcamper pc-{CAMPER}" transform="translate(160 340) scale(1.35)">'
        '<g class="bwalk"><g class="bbob"><g class="bfall">'
        f'<g class="bcol">{_T_BODY}</g><use {held.format(g="p90", x=-6, y=-67, w=44, h=17.6)}/>'
        + _FLASH.format(cls="", p="30,-56 44,-60 40,-52 46,-48 30,-49")
        + _tag(camper) + f'<text class="bsig" x="-40" y="-106">{escape(octagon.signature(camper))}</text>'
        f'<g class="bnotes">{notes}</g></g></g></g></g>')
    ct_svg = (
        '<g class="bct" transform="translate(880 340) scale(1.35)"><g class="bctwalk"><g class="bctface">'
        f'{_CT_BODY}<use {held.format(g="m4", x=-10, y=-66, w=56, h=18.7)}/>'
        + _FLASH.format(cls=" f1", p="36,-55 50,-60 46,-52 52,-47 36,-50")
        + _FLASH.format(cls=" f2", p="36,-55 50,-60 46,-52 52,-47 36,-50")
        + "</g></g></g>")
    shots = "".join(_line(t, 831, 268, x + 6, 282) for x, t in zip(MATE_X, KILL_TIMES))
    spray = "".join(_line(t, 341, 270, x, y, 1.6) for t, x, y in SPRAY)
    puffs = "".join(f'<circle class="bflash" style="--t:{t}" cx="{x}" cy="{y}" r="{r}" fill="#bfae8f"/>' for t, x, y, r in PUFFS)
    stage = (
        '<svg class="bstage" viewBox="0 0 1000 420" preserveAspectRatio="xMidYMid meet" aria-hidden="true">'
        f'<defs>{_symbols()}</defs>'
        '<rect x="0" y="340" width="1000" height="80" fill="#2a2015"/><rect x="0" y="338" width="1000" height="3" fill="#4a3b26"/>'
        '<rect x="600" y="150" width="400" height="190" fill="#2e2418" opacity=".55"/>'
        + camper_svg
        + f'<g {_BUSH_SCALE}><g class="bbush">{_BUSH}</g></g><g {_BUSH_SCALE}><g class="beyes">{_EYES}</g></g>' + _MEET
        + mate_svg + ct_svg + shots + spray + puffs
        + _line(CAMPER_DIES, 871, 268, 305, 282, 2.4)
        + "</svg>")
    m4 = f'<svg viewBox="0 0 120 40"><path fill="#FFF" fill-rule="evenodd" d="{_path("m4a4")}"/></svg>'
    feed = "".join(f'<div class="bkill" style="--t:{t}"><span class="bct-name">CT</span>{m4}'
                   f'<span class="bvic pc-{escape(p["slug"])}">{escape(_name(p))}</span></div>'
                   for p, t in [*zip(mates, KILL_TIMES), (camper, CAMPER_DIES)])
    return (f'<div class="bscene" aria-hidden="true">{stage}<div class="bfeed">{feed}</div>'
            '<div class="bbanner"><span>OPPONENTS WIN</span><small>MOD LOSE</small></div></div>')
