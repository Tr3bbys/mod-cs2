"""Three more rare home page intros (Treb, 31 Dec 2026), each about one play in ten, in place of MOD WIN.

- Sy, "hero": walks into a site full of the other team, a cartoon dust cloud with CRACK, POP and friends,
  five kills, defuses the bomb, and walks out carrying Treb past the clapping team. Treb: "My Hero".
- Treb, "sens": shoots at a CT who keeps strafing, keeps changing his sensitivity, shoots faster and
  faster, and the CT kills him with one bullet and walks on.
- dP^, "rampage": leaps from one to the next like a superhero, cape and all, and kills all five while the rest of us watch with big eyes, clapping.

Original flat drawings, no game art; the bodies and guns come from bushintro. Nobody on the other team
has a name. Timings live in style.css under ".boom.go.hero", ".boom.go.sens" and ".boom.go.rampage";
the intro script picks the mode."""
from __future__ import annotations

from html import escape

from . import bushintro

OPP = "#9a7a4e"   # the other team's shirts
CHANCE = 0.1      # each of these is one play in ten


def _player(roster, slug):
    return next((p for p in roster if p["slug"] == slug), None)


def _held(prefix: str, gun: str = "ak") -> str:
    w, h, x, y = (54, 18, -8, -66) if gun == "ak" else (56, 18.7, -10, -66)
    return f'<use class="bheld" href="#{prefix}-{gun}" x="{x}" y="{y}" width="{w}" height="{h}"/>'


def _body(slug: str | None, ct: bool = False) -> str:
    if ct:
        return bushintro._CT_BODY
    if slug:
        return f'<g class="bcol">{bushintro._T_BODY}</g>'
    return f'<g style="color:{OPP}">{bushintro._T_BODY}</g>'


def _feed(prefix_gun: str, rows) -> str:
    """rows: (time, killer html, victim html)."""
    path = bushintro._path(prefix_gun)
    gun = f'<svg viewBox="0 0 120 40"><path fill="#FFF" fill-rule="evenodd" d="{path}"/></svg>'
    return '<div class="bfeed">' + "".join(
        f'<div class="bkill" style="--t:{t}">{k}{gun}{v}</div>' for t, k, v in rows) + "</div>"


def _who(p) -> str:
    return f'<span class="bvic pc-{escape(p["slug"])}">{escape(bushintro._name(p))}</span>'


_T_NAME = '<span class="bct-name xopp">T</span>'
_CT_NAME = '<span class="bct-name">CT</span>'


def _stage(prefix: str, body: str) -> str:
    return ('<svg class="bstage" viewBox="0 0 1000 420" preserveAspectRatio="xMidYMid meet" aria-hidden="true">'
            f'<defs>{bushintro._symbols(prefix)}</defs>'
            '<rect x="0" y="340" width="1000" height="80" fill="#2a2015"/><rect x="0" y="338" width="1000" height="3" fill="#4a3b26"/>'
            + body + "</svg>")


def _banner(top: str, small: str, win: bool) -> str:
    return (f'<div class="bbanner{" xwin" if win else ""}"><span>{escape(top)}</span><small>{escape(small)}</small></div>')


# ---------- Sy: the hero ----------

SY_ENEMIES = (625, 690, 760, 830, 905)
SY_WORDS = ((1.9, 640, 175, "CRACK!", -8), (2.3, 905, 185, "POP!", 7), (2.7, 700, 125, "WHAM!", -4),
            (3.1, 860, 135, "BANG!", 6), (3.5, 615, 215, "KAPOW!", -10), (3.9, 925, 240, "CRUNCH!", 5),
            (4.3, 765, 105, "POW!", -3))
SY_KILLS = (2.0, 2.6, 3.2, 3.8, 4.4)
SY_CLAPS = ((7.0, 0), (7.3, 1), (7.6, 2), (7.9, 0), (8.2, 1), (8.5, 2), (8.8, 0), (9.1, 1))


def _burst(t, x, y, word, rot) -> str:
    pts = " ".join(f"{x + dx},{y + dy}" for dx, dy in ((0, -46), (16, -22), (52, -30), (30, -4), (58, 22), (20, 18), (10, 46),
                                                       (-8, 20), (-48, 34), (-26, 2), (-56, -20), (-18, -18)))
    return (f'<g transform="rotate({rot} {x} {y})"><g class="xsword" style="--t:{t}"><polygon points="{pts}" fill="#ffd23f" '
            f'stroke="#0B0C0E" stroke-width="3"/><text x="{x}" y="{y + 9}" text-anchor="middle" class="xsboom">{word}</text></g></g>')


def hero_html(roster: list[dict]) -> str:
    sy, treb = _player(roster, "sy"), _player(roster, "treb")
    mates = [p for p in roster if p["slug"] not in ("sy", "treb")][:3]
    if sy is None or treb is None or len(mates) < 3:
        return ""
    pre = "xs"
    mate_svg = "".join(
        f'<g class="xsmate pc-{escape(p["slug"])}" transform="translate({x} 340) scale(1.2)">{_body(p["slug"])}{_held(pre)}{bushintro._tag(p)}</g>'
        for p, x in zip(mates, (90, 160, 230)))
    claps = "".join(f'<text class="xsclapt" style="--t:{t}" x="{(90, 160, 230)[i]}" y="{214 - (j % 2) * 10}" text-anchor="middle">CLAP!</text>'
                    for j, (t, i) in enumerate(SY_CLAPS))
    site = ('<rect x="560" y="120" width="440" height="220" fill="#33281b"/><text x="930" y="250" class="xssite">A</text>'
            '<g class="xsbomb"><rect x="770" y="326" width="30" height="14" rx="2" fill="#5b4a2f" stroke="#111"/>'
            '<circle class="xsled" cx="785" cy="331" r="3" fill="#ff3b30"/></g>')
    enemies = "".join(f'<g transform="translate({x} 340) scale(1.3)"><g class="xsopp"><g transform="scale(-1 1)">{_body(None)}{_held(pre)}</g></g>'
                      f'<g class="xsdown"><g transform="rotate(88)">{_body(None)}</g></g></g>' for x in SY_ENEMIES)
    treb_down = (f'<g class="xstrebdown pc-treb" transform="translate(705 340) scale(1.3)"><g transform="rotate(-88)">{_body("treb")}</g>{bushintro._tag(treb, -45, -22)}</g>')
    sy_in = (f'<g class="xssy pc-sy" transform="translate(300 340) scale(1.35)"><g class="xswalk"><g class="bbob">{_body("sy")}{_held(pre)}{bushintro._tag(sy)}'
             '</g></g></g>')
    sy_def = f'<g class="xsdefuse pc-sy" transform="translate(745 340) scale(1.35)"><g class="xskneel">{_body("sy")}{bushintro._tag(sy)}</g></g>'
    # Treb, 31 Dec: Treb across Sy's arms at chest height, head forward; the bubble's tail points at Treb's head
    sy_out = (f'<g class="xscarry" transform="translate(760 340) scale(1.35)"><g class="xsout">'
              f'<g transform="scale(-1 1)"><g class="pc-sy">{_body("sy")}</g>'
              f'<g class="pc-treb" transform="translate(-38 -50) rotate(84)">{_body("treb")}</g>'
              '<g><rect x="-4" y="-56" width="30" height="6" rx="3" fill="#c9a27e"/>'
              '<rect x="-4" y="-44" width="30" height="6" rx="3" fill="#c9a27e"/></g></g>'
              + bushintro._tag(sy) + bushintro._tag(treb, -72, -56, "end") +
              '<g class="xsbubble"><rect x="-150" y="-150" width="124" height="38" rx="12" fill="#FFF"/>'
              '<path d="M-58 -113l14 38 6 -38z" fill="#FFF"/><text x="-88" y="-124" text-anchor="middle">My Hero &#9829;</text></g>'
              '</g></g>')
    # Treb, 31 Dec: Treb shouts for help from the floor of the site until Sy picks him up
    help_me = ('<g class="xshelp"><g class="xshelpwob"><rect x="520" y="168" width="150" height="40" rx="12" fill="#FFF"/>'
               '<path d="M596 207l12 108 6 -108z" fill="#FFF"/>'
               '<text x="595" y="196" text-anchor="middle">HELP! HELP!</text></g></g>')
    cloud = ('<g class="xscloud"><g class="xswobble">'
             + "".join(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{c}"/>' for cx, cy, r, c in (
                 (700, 270, 70, "#c9b48f"), (790, 240, 85, "#d8c6a2"), (880, 275, 68, "#c2ac86"), (760, 305, 60, "#bda781"),
                 (850, 310, 55, "#cbb894"), (650, 310, 45, "#d3c09c"), (930, 315, 40, "#c6b08b")))
             + '<path d="M690 230l-40 -30M880 220l40 -40M760 200l-10 -50" stroke="#8a7550" stroke-width="5" stroke-linecap="round"/>'
             + "</g></g>")
    flying = (f'<g transform="translate(760 220)"><g class="xsfly f1">{_held(pre)}</g></g>'
              f'<g transform="translate(820 230)"><g class="xsfly f2">{_held(pre)}</g></g>')
    words = "".join(_burst(*w) for w in SY_WORDS)
    stage = _stage(pre, site + mate_svg + treb_down + enemies + sy_in + sy_def + cloud + flying + words + sy_out + claps + help_me)
    feed = _feed("ak47", [(t, _who(sy), _T_NAME) for t in SY_KILLS])
    hud = ('<div class="xsdefbar"><span>DEFUSING</span><i></i></div>'
           '<div class="xsdefused">BOMB HAS BEEN DEFUSED</div>')
    return (f'<div class="xsscene" aria-hidden="true">{stage}{feed}{hud}'
            + _banner("MOD WIN", f"{bushintro._name(sy)}, 1v5 and the defuse", True) + "</div>")


# ---------- Treb: the sensitivity ----------

TREB_SENS = ((1.3, "1.6"), (2.3, "0.4"), (3.1, "3.2"), (3.8, "0.15"), (4.4, "6.0"), (4.9, "0.08"), (5.3, "9.5"), (5.6, "0.75"))
TREB_SHOTS = (0.6, 1.0, 1.8, 2.1, 2.7, 2.9, 3.3, 3.45, 3.6, 4.0, 4.12, 4.24, 4.36, 4.6, 4.7, 4.8, 4.9, 5.05, 5.15, 5.25,
              5.35, 5.45, 5.55, 5.65)
TREB_DIES = 6.1


def sens_html(roster: list[dict]) -> str:
    treb = _player(roster, "treb")
    if treb is None:
        return ""
    pre = "xt"
    # Treb, 31 Dec: the rest of the team already dead, piled up behind him, heads to the right, names by the heads
    pile = "".join(
        f'<g class="xtpile pc-{escape(p["slug"])}" transform="translate({x} {y})"><g transform="rotate(88)">{_body(p["slug"])}</g>'
        f'{bushintro._tag(p, 94, 5, "start")}</g>'
        for p, (x, y) in zip([p for p in roster if p["slug"] != "treb"][:4], ((300, 336), (310, 320), (320, 304), (330, 288))))
    me = (f'<g class="xtme pc-treb" transform="translate(190 340) scale(1.35)"><g class="xtfall">{_body("treb")}{_held(pre)}{bushintro._tag(treb)}'
          + bushintro._FLASH.format(cls=" xtmf", p="30,-56 44,-60 40,-52 46,-48 30,-49") + "</g></g>")
    ct = (f'<g class="xtct" transform="translate(760 340) scale(1.35)"><g class="xtwalkon"><g class="xtstrafe"><g class="bctface">'
          f'{_body(None, ct=True)}{_held(pre, "m4")}'
          + bushintro._FLASH.format(cls=" xtcf", p="36,-55 50,-60 46,-52 52,-47 36,-50") + "</g></g></g></g>")
    ends = [(990, 150 + (i * 37) % 60) if i % 2 == 0 else (560 + (i * 71) % 380, 338) for i in range(len(TREB_SHOTS))]
    misses = "".join(bushintro._line(t, 252, 270, x, y, 1.4).replace("bflash", "xtshot")
                     for t, (x, y) in zip(TREB_SHOTS, ends))
    cross = ('<g class="xtcross"><g stroke="#7CFFB2" stroke-width="2.2" fill="none" transform="translate(760 245)">'
             '<circle r="14"/><path d="M0 -22v10M0 12v10M-22 0h10M12 0h10"/></g></g>')
    kill = bushintro._line(TREB_DIES, 709, 268, 198, 242, 2.4).replace("bflash", "xtkill")
    stage = _stage(pre, '<rect x="600" y="150" width="400" height="190" fill="#2e2418" opacity=".55"/>' + pile + me + ct + misses + cross + kill)
    hs = ('<svg class="rhs" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6" fill="none" stroke="#FFF" stroke-width="2"/>'
          '<path d="M8 0v5M8 11v5M0 8h5M11 8h5" stroke="#FFF" stroke-width="2"/></svg>')
    feed = _feed("m4a4", [(TREB_DIES, _CT_NAME, hs + _who(treb))])
    console = ('<div class="xtcon"><div class="xtcl">] sensitivity 0.75</div>'
               + "".join(f'<div class="xtcl xtnew" style="--t:{t}">] sensitivity {v}</div>' for t, v in TREB_SENS) + "</div>")
    return (f'<div class="xtscene" aria-hidden="true">{stage}{feed}{console}'
            + _banner("OPPONENTS WIN", "MOD LOSE", False) + "</div>")


# ---------- dP^: the rampage ----------

# Treb, 31 Dec: five of them; he leaps to each like a superhero, lands, and shoots
DP_ENEMIES = ((420, 0.8), (540, 1.5), (660, 2.2), (780, 2.9), (900, 3.6))


def rampage_html(roster: list[dict]) -> str:
    dp = _player(roster, "dp")
    mates = [p for p in roster if p["slug"] != "dp"][:4]
    if dp is None or len(mates) < 4:
        return ""
    pre = "xd"
    eyes = ('<g class="xdeyes"><ellipse cx="-4.5" cy="-77" rx="4.5" ry="6" fill="#FFF" stroke="#111" stroke-width=".8"/>'
            '<ellipse cx="4.5" cy="-77" rx="4.5" ry="6" fill="#FFF" stroke="#111" stroke-width=".8"/>'
            '<circle cx="-4" cy="-76" r="1.8" fill="#111"/><circle cx="5" cy="-76" r="1.8" fill="#111"/></g>')
    mate_svg = "".join(
        f'<g class="xdmate pc-{escape(p["slug"])}" transform="translate({x} 340) scale(1.15)">{_body(p["slug"])}{eyes}{bushintro._tag(p, 0, -95)}</g>'
        for p, x in zip(mates, (50, 105, 160, 215)))
    claps = "".join(f'<text class="xdclap" style="--t:{2.0 + 0.35 * j}" x="{(50, 105, 160, 215)[j % 4]}" y="{222 - (j % 2) * 10}" '
                    'text-anchor="middle">CLAP!</text>' for j in range(12))
    enemies = "".join(
        f'<g transform="translate({x} 340) scale(1.3)"><g class="xdopp" style="--t:{t}"><g transform="scale(-1 1)">{_body(None)}'
        f'{_held(pre)}</g></g></g>' for x, t in DP_ENEMIES)
    shots = "".join(bushintro._line(t - 0.05, x - 64, 268, x - 4, 246, 2.2).replace("bflash", "xdshot") for x, t in DP_ENEMIES)
    me = (f'<g class="xdme pc-dp" transform="translate(290 340) scale(1.35)"><g class="xdrun"><g class="xdhop">'
          f'<path class="xdlines" d="M-26 -60h-30M-30 -44h-40M-24 -28h-26" stroke="#FFF" stroke-width="3" stroke-linecap="round" opacity=".7"/>'
          '<path class="xdcape" d="M-9 -62L-46 -44L-40 -18L-7 -36z" fill="#c8352b"/>'
          f'{_body("dp")}{_held(pre)}{bushintro._tag(dp)}' + bushintro._FLASH.format(cls=" xdmf", p="30,-56 44,-60 40,-52 46,-48 30,-49")
          + "</g></g></g>")
    stage = _stage(pre, '<rect x="340" y="150" width="660" height="190" fill="#2e2418" opacity=".5"/>' + mate_svg + enemies + shots + me + claps)
    feed = _feed("ak47", [(t, _who(dp), _T_NAME) for _, t in DP_ENEMIES])
    return (f'<div class="xdscene" aria-hidden="true">{stage}{feed}<div class="xdtag">RAMPAGE!</div>'
            + _banner("MOD WIN", f"{bushintro._name(dp)} on the rampage", True) + "</div>")
