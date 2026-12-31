"""CS2 scribbles for the Playbook margins (Treb, 31 Dec 2026).

Two kinds, by the gap they fit: SQUARE ones go in the top right corner between the heading and the board,
WIDE ones go along the bottom under the note. To add more, draw one in the same felt tip style and add it to
the right list: for_page picks them in turn, so new ones show up without any other change.
"""

RED, BLUE = "#c8352b", "#1d2a4a"


def _svg(box: str, body: str) -> str:
    return f'<svg class="sbdood sbscrib" viewBox="{box}">{body}</svg>'


def _t(x, y, words, col=BLUE, size=26, mark=False, rot=0):
    cls = "sbsvgmark" if mark else "sbsvgtext"
    return (f'<text x="{x}" y="{y}" class="{cls}" fill="{col}" font-size="{size}" text-anchor="middle"'
            f' transform="rotate({rot} {x} {y})">{words}</text>')


def _g(col, body, w=3):
    return f'<g stroke="{col}" stroke-width="{w}">{body}</g>'


C4 = _svg("0 0 120 120", _g(BLUE, '<rect x="18" y="40" width="70" height="46" rx="5"/><path d="M30 40 v-8 h20 v8 M58 40 v-8 h20 v8"/>'
          '<rect x="30" y="52" width="34" height="14"/><path d="M88 60 q14 -6 10 -22 t12 -20"/>')
          + _g(RED, '<path d="M96 70 l8 4 M98 82 l9 1"/>') + _t(58, 108, "beep beep", RED, 22, rot=-4))
SMOKE = _svg("0 0 120 120", _g(BLUE, '<rect x="16" y="66" width="22" height="40" rx="6"/><path d="M20 66 v-6 h14 v6"/>')
             + _g(BLUE, '<circle cx="58" cy="44" r="16"/><circle cx="80" cy="34" r="18"/><circle cx="96" cy="52" r="14"/>'
                  '<circle cx="72" cy="58" r="14"/>', 2.5) + _t(80, 96, "smoke it!", RED, 24, rot=-6))
FLASH = _svg("0 0 120 120", _g(BLUE, '<rect x="44" y="50" width="26" height="44" rx="8"/><path d="M48 50 v-8 h18 v8 M66 44 q10 -4 8 -14"/>')
             + _g(RED, '<path d="M57 34 v-18 M36 44 l-12 -12 M78 44 l12 -12 M30 66 h-16 M84 66 h16"/>')
             + _t(58, 114, "TURN AWAY", RED, 20, mark=True, rot=-3))
SITES = _svg("0 0 120 120", _g(RED, '<path d="M10 40 q4 -32 36 -28 q30 6 18 34 q-12 24 -40 12" />'
                                    '<path d="M66 82 q4 -30 34 -24 q22 8 10 32 q-14 20 -42 6"/>')
             + _t(36, 44, "A", BLUE, 34, mark=True) + _t(90, 90, "B", BLUE, 34, mark=True))
SKULL = _svg("0 0 120 120", _g(BLUE, '<path d="M30 56 q0 -34 30 -34 q30 0 30 34 q0 12 -10 16 v12 h-40 v-12 q-10 -4 -10 -16 z"/>'
                                     '<circle cx="47" cy="54" r="7"/><circle cx="73" cy="54" r="7"/><path d="M56 70 l4 -6 4 6"/>')
             + _t(60, 112, "HS", RED, 26, mark=True) + _g(RED, '<path d="M90 96 v16 M97 96 v16 M104 96 v16 M111 96 v16 M86 110 l30 -12"/>', 2.5))
KIT = _svg("0 0 120 120", _g(BLUE, '<path d="M30 46 h56 l6 40 h-68 z"/><path d="M48 46 q0 -14 12 -14 q12 0 12 14"/>'
                                   '<path d="M50 66 h20 M60 56 v20"/>') + _t(60, 112, "kit up CTs", RED, 22, rot=-3))
GG = _svg("0 0 120 120", _g(RED, '<path d="M60 100 q-46 -30 -40 -60 q6 -22 30 -14 q8 4 10 12 q2 -8 10 -12 q24 -8 30 14 q6 30 -40 60 z"/>')
          + _t(60, 62, "GG WP", BLUE, 19, mark=True, rot=-6))
MOD_LOGO = _svg("0 0 140 110", _g(RED, '<path d="M14 58 q4 -44 58 -44 q56 0 56 40 q0 42 -60 42 q-50 0 -52 -36 q2 -10 8 -16"/>', 3)
                + _t(70, 68, "MOD", BLUE, 40, mark=True, rot=-5) + _g(BLUE, '<path d="M30 82 q40 8 80 -4"/>', 2.5))
SQUARE = [C4, SMOKE, MOD_LOGO, FLASH, SITES, SKULL, KIT, GG]

ECO = _svg("0 0 260 60", _t(56, 40, "$$$?", BLUE, 34, mark=True) + _g(RED, '<path d="M14 18 l86 26 M14 44 l86 -26"/>')
           + _t(170, 42, "eco. SAVE!", RED, 30, rot=-3))
FEED = _svg("0 0 260 60", _g(BLUE, '<rect x="6" y="10" width="248" height="40" rx="6" stroke-dasharray="7 5"/>'
                                  '<path d="M20 34 h34 v-6 h10 v10 h-8 v8 h-8 v-8 h-28 z"/>', 2.5)
            + _t(150, 39, "1v3 clutch!", BLUE, 28) + _g(RED, '<path d="M218 30 l8 9 16 -18"/>'))
AWP = _svg("0 0 260 60", _g(BLUE, '<path d="M8 34 h150 l10 -8 h40 v14 h-24 l-10 14 h-14 l4 -14 h-156 z"/>'
                                 '<rect x="96" y="16" width="44" height="10" rx="4"/>', 2.5)
           + _t(226, 26, "one tap", RED, 26, rot=-8) + _g(RED, '<path d="M210 34 q-10 10 -26 6"/>', 2.5))
BEEP = _svg("0 0 260 60", _g(RED, '<path d="M8 32 h40 l8 -18 10 34 10 -28 8 12 h40 l8 -18 10 34 10 -28 8 12 h40"/>', 3)
            + _t(226, 40, "35s...", BLUE, 28))
WIDE = [ECO, FEED, AWP, BEEP]


def for_page(n: int) -> list[str]:
    """The scribbles for board page n: one square and, on two pages in three, one wide one as well."""
    square = f'<div class="sbscr sbscr-sq">{SQUARE[n % len(SQUARE)]}</div>'
    if n % 3 == 0:
        return [square]
    return [square, f'<div class="sbscr sbscr-wide">{WIDE[n % len(WIDE)]}</div>']
