"""The second rare home page intro (Treb, 31 Dec 2026). About one play in ten, in place of MOD WIN:
rosso walks in alone, stopping to check every spot like a pro (head and gun on each one) and sees nobody, gets his flash out, and a CT walks
round the corner and kills him mid-throw. The flash pops on nobody, and he rages in dead chat about the timing.

Original flat drawings, no game art; the bodies and guns come from bushintro. The CT has no name.
Timings live in style.css under ".boom.go.rosso"; the intro script picks the mode."""
from __future__ import annotations

import math
from html import escape

from . import bushintro

HERO = "rosso"
ROSSO_CHANCE = 0.1   # share of intro plays that are this one (SandZ's bush is another 0.1)
# Treb, 31 Dec: no crosshairs. He walks in short steps and stops to check a spot at each stop:
# (x, y, time, callout, where he stands). Nobody there, every time. "Back" is behind him, so he turns round.
CHECKS = ((250, 175, 0.62, "Window", 45), (75, 290, 1.27, "Back", 90), (905, 245, 1.92, "Long", 135),
          (470, 135, 2.57, "Heaven", 180), (600, 318, 3.22, "Box", 225), (652, 262, 3.87, "Close", 280))
_EYE_X, _EYE_Y = 140, 240   # his eye on the stage before he walks
DIES = 5.65
RAGE = (  # (time, line): dead chat, as it looks in game
    (6.9, "THE TIMING?!"),
    (7.4, "ARE YOU SERIOUS"),
)

def _look(x, y, t, word, stood) -> str:
    """A soft sight cone from his eye to the spot, and the callout he is checking."""
    ex = _EYE_X + stood
    dx, dy = x - ex, y - _EYE_Y
    n = math.hypot(dx, dy) or 1
    px, py = -dy / n * 26, dx / n * 26
    pts = f"{ex},{_EYE_Y} {x + px:.0f},{y + py:.0f} {x - px:.0f},{y - py:.0f}"
    return (f'<g class="xrlook" style="--t:{t}"><polygon points="{pts}" fill="#FFF" opacity=".16"/>'
            f'<circle cx="{x}" cy="{y}" r="5" fill="none" stroke="#E8EEF4" stroke-width="1.6"/>'
            f'<text class="xrcall" x="{x}" y="{y - 14}" text-anchor="middle">{escape(word)}</text></g>')


_NADE = ('<g class="xrnade"><rect x="4" y="-104" width="10" height="16" rx="3" fill="#cfd6dd" stroke="#111" stroke-width="1"/>'
         '<rect x="5" y="-108" width="8" height="5" fill="#7c8590"/></g>')
_PIN = '<circle class="xrpin" cx="16" cy="-108" r="3" fill="none" stroke="#d8c27a" stroke-width="1.6"/>'
_WALL = ('<rect x="650" y="120" width="350" height="220" fill="#3a2e20"/><rect x="650" y="120" width="8" height="220" fill="#54432d"/>'
         '<rect x="760" y="175" width="60" height="44" fill="#1d1710"/><rect x="880" y="175" width="60" height="44" fill="#1d1710"/>'
         '<rect x="880" y="225" width="48" height="115" fill="#241c13"/>')
_SET = ('<rect x="40" y="290" width="70" height="50" fill="#5a4630"/><path d="M40 290l70 50M110 290l-70 50" stroke="#47372a" stroke-width="3"/>'
        '<rect x="200" y="140" width="110" height="70" fill="#2e2418" opacity=".7"/><rect x="225" y="155" width="50" height="40" fill="#15110c"/>'
        '<rect x="420" y="110" width="120" height="14" fill="#4a3b26"/><rect x="575" y="300" width="50" height="40" fill="#5a4630"/>')


def scene_html(roster: list[dict]) -> str:
    hero = next((p for p in roster if p["slug"] == HERO), None)
    if hero is None:
        return ""
    held = 'class="bheld" href="#rg-{g}" x="{x}" y="{y}" width="{w}" height="{h}"'
    hero_svg = (
        f'<g class="xrhero pc-{HERO}" transform="translate(140 340) scale(1.35)">'
        '<g class="xrwalk"><g class="xrbob"><g class="xrfall"><g class="xrturn">'
        f'<g class="bcol">{bushintro._T_BODY}</g><g class="xraim"><use class="xrgun" {held.format(g="ak", x=-8, y=-66, w=54, h=18)}/></g>'
        '</g>' + bushintro._tag(hero) + _NADE + _PIN
        + '<text class="xrradio" x="-30" y="-118">Flashbang out!</text></g></g></g></g>')
    ct_svg = (
        '<g class="xrct" transform="translate(745 340) scale(1.35)"><g class="xrctwalk"><g class="bctface">'
        f'{bushintro._CT_BODY}<use {held.format(g="m4", x=-10, y=-66, w=56, h=18.7)}/>'
        + bushintro._FLASH.format(cls=" xrf", p="36,-55 50,-60 46,-52 52,-47 36,-50")
        + "</g></g></g>")
    checks = "".join(_look(*c) for c in CHECKS)
    stage = (
        '<svg class="bstage" viewBox="0 0 1000 420" preserveAspectRatio="xMidYMid meet" aria-hidden="true">'
        f'<defs>{bushintro._symbols("rg")}</defs>'
        '<rect x="0" y="340" width="1000" height="80" fill="#2a2015"/><rect x="0" y="338" width="1000" height="3" fill="#4a3b26"/>'
        + _SET + ct_svg + _WALL + hero_svg + checks
        + bushintro._line(DIES, 581, 268, 426, 242, 2.4).replace("bflash", "xrshot")
        + '<rect class="xrfloor" x="444" y="327" width="13" height="10" rx="3" fill="#cfd6dd"/>'
        + '<circle class="xrpop" cx="450" cy="328" r="60" fill="#fff"/>'
        + "</svg>")
    m4 = f'<svg viewBox="0 0 120 40"><path fill="#FFF" fill-rule="evenodd" d="{bushintro._path("m4a4")}"/></svg>'
    name = escape(bushintro._name(hero))
    feed = (f'<div class="bkill" style="--t:{DIES}"><span class="bct-name">CT</span>{m4}'
            f'<span class="bvic pc-{HERO}">{name}</span></div>')
    chat = "".join(f'<div class="xrline" style="--t:{t}"><span class="xrdead">*DEAD*</span> '
                   f'<span class="bvic pc-{HERO}">{name}</span> : {escape(line)}</div>' for t, line in RAGE)
    return (f'<div class="xrscene" aria-hidden="true">{stage}<div class="bfeed">{feed}</div>'
            f'<div class="xrchat">{chat}</div>'
            '<div class="bbanner"><span>OPPONENTS WIN</span><small>MOD LOSE</small></div></div>')
