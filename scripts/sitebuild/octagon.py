"""Player attributes, Football Manager style: a shape of six attributes scored 1 to 10, his shape
against a goal shape, with the numbers listed beside it, his playing style and a Premier bar.

Only attributes that can be compared with other players are shown: the six report card areas that
are scored against the whole server. Discipline (our side only) stays in the report card, and
clutches are shown as his win rate next to the team's, as the demos only give that detail for us.

The goal shape is real: the average scores of other players in our own games, either those who
played the same role or those at a Premier rating. The five of us are left out of it, so nobody is
compared with himself. Opponents are only ever counted in these averages, never named."""
from __future__ import annotations

import json
import math
from collections import Counter
from html import escape
from pathlib import Path

from . import insights, reportcard, roles
from .data import Match

# Each player's gaming setup picture, shown in his Playing style card (Treb, 24 Dec 2026).
SETUPS_DIR = Path(__file__).resolve().parent / "assets" / "setups"

PKG = Path(__file__).resolve().parent
ORDER = ["Firepower", "Aim", "Opening duels", "Trading", "Staying alive", "Utility"]
# Roles the team gives a player, shown beside what the demos show. Set by the team, not measured.
TEAM_ROLES: dict[str, dict[str, str]] = {}
BANDS = [(10000, 14999), (15000, 19999), (20000, 24999), (25000, 99999)]
GUIDE_MIN = 20         # player-games behind a goal before it is more than a guide
GOAL_MIN = 10          # player-games needed before a band's goal is shown for an attribute
MISSION = 20000


def _band_label(lo: int, hi: int) -> str:
    return f"{lo:,} and up" if hi >= 99999 else f"{lo:,} to {hi:,}"


def clutch_record(matches: list[Match], steamids) -> tuple[int, int]:
    """(clutches won, clutch rounds) over his team games."""
    ids, won, total = set(steamids), 0, 0
    for m in matches:
        for sid, d in reportcard._side_detail(m).items():
            if sid in ids:
                total += len(d.get("clutches") or [])
                won += d.get("clutches_won") or 0
    return won, total


def attributes(matches: list[Match], steamids) -> dict[str, float]:
    return {a: v["score"] for a, v in reportcard.career_card(matches, steamids).items() if a in ORDER}


def goals(matches: list[Match], roster: list[dict]) -> dict[str, dict]:
    """{band label: {"n": player-games, "attrs": {attr: average score}}} from players who aren't us."""
    ours = {s for p in roster for s in p.get("steamids", [p["steamid"]])}
    acc = {_band_label(*b): {} for b in BANDS}
    games = {k: 0 for k in acc}
    for m in matches:
        ranks = m.summary.get("ranks") or {}
        if not ranks:
            continue
        sb = m.summary["scoreboard"]
        for row in sb["my_team"] + sb["opponents"]:
            sid = row["steamid"]
            rk = (ranks.get(row.get("name")) or {}).get("rank_old") or 0
            if sid in ours or rk < 1000:
                continue
            band = next((_band_label(lo, hi) for lo, hi in BANDS if lo <= rk <= hi), None)
            if not band:
                continue
            games[band] += 1
            card = reportcard.match_card(m, [sid]) or {}
            vals = {a: v["score"] for a, v in card.items()}
            for a, v in vals.items():
                acc[band].setdefault(a, []).append(v)
    return {b: {"n": games[b], "attrs": {a: sum(v) / len(v) for a, v in acc[b].items() if len(v) >= GOAL_MIN}}
            for b in acc if games[b]}


def _role_label(side: str, role: str) -> str:
    return f"Typical {role if role == 'AWPer' else role.lower()} ({side} side)"


def role_goals(matches: list[Match], roster: list[dict]) -> dict[str, dict]:
    """{"Typical anchor (CT side)": {"n", "attrs"}}: the average scores of players who aren't us,
    in games where they played that role on that side."""
    ours = {s for p in roster for s in p.get("steamids", [p["steamid"]])}
    every = roles.all_roles(matches)
    acc: dict[str, dict[str, list]] = {}
    games: Counter = Counter()
    for m in matches:
        for sid, sides in every.get(m.match_id, {}).items():
            if sid in ours:
                continue
            card = None
            for side, d in sides.items():
                if "role" not in d:
                    continue
                card = card or reportcard.match_card(m, [sid]) or {}
                lab = _role_label(side, d["role"])
                games[lab] += 1
                for a, v in card.items():
                    acc.setdefault(lab, {}).setdefault(a, []).append(v["score"])
    order = [_role_label("CT", r) for r in roles.CT_ROLES] + [_role_label("T", r) for r in roles.T_ROLES]
    return {lab: {"n": games[lab], "attrs": {a: sum(v) / len(v) for a, v in acc[lab].items() if len(v) >= GOAL_MIN}}
            for lab in order if games[lab] >= GOAL_MIN}


def style(matches: list[Match], steamids) -> dict[str, dict]:
    """side -> {"role", "games", "of", "counts"}: the role he played most on each side."""
    ids = set(steamids)
    every = roles.all_roles(matches)
    cnt = {"CT": Counter(), "T": Counter()}
    for g in every.values():
        for sid, sides in g.items():
            if sid in ids:
                for side, d in sides.items():
                    if "role" in d:
                        cnt[side][d["role"]] += 1
    out = {}
    for side, c in cnt.items():
        if c:
            role, k = c.most_common(1)[0]
            out[side] = {"role": role, "games": k, "of": sum(c.values()), "counts": c}
    return out


def _pt(i: int, score: float, r: float = 100, c: float = 150) -> tuple[float, float]:
    ang = -math.pi / 2 + i * 2 * math.pi / len(ORDER)
    k = max(0.0, min(10.0, score)) / 10 * r
    return c + k * math.cos(ang), c + k * math.sin(ang)


def _poly(scores: dict[str, float]) -> str:
    """Points through the attributes that have a score. An attribute with none is skipped, not
    drawn at zero, so a missing goal never looks like a goal of nothing."""
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in (_pt(i, scores[a]) for i, a in enumerate(ORDER) if a in scores))


def _cls(v: float | None) -> str:
    if v is None:
        return "na"
    return "good" if v >= reportcard.STRONG else "weak" if v <= reportcard.WEAK else "mid"


def _premier_bar(actual: int | None, est: dict | None) -> str:
    lo_s, hi_s = 5000, 30000
    def x(v):
        return 20 + (max(lo_s, min(hi_s, v)) - lo_s) / (hi_s - lo_s) * 560
    parts = [f'<line x1="20" y1="40" x2="580" y2="40" stroke="#3A2A18" stroke-width="10" stroke-linecap="round"/>']
    for t in range(5000, 30001, 5000):
        parts.append(f'<text x="{x(t):.0f}" y="74" text-anchor="middle" class="pbtick">{t // 1000}k</text>')
    parts.append(f'<line x1="{x(MISSION):.0f}" y1="22" x2="{x(MISSION):.0f}" y2="58" stroke="#38A6C4" stroke-width="3"/>'
                 f'<text x="{x(MISSION):.0f}" y="16" text-anchor="middle" class="pblabel goal">Goal 20,000</text>')
    if est:
        gl_, gh_ = est["guide_low"], est["guide_high"]
        parts.append(f'<rect x="{x(gl_):.0f}" y="31" width="{max(4, x(gh_) - x(gl_)):.0f}" height="18" rx="9" '
                     f'fill="#D08A2A" fill-opacity=".45" stroke="#D08A2A" stroke-width="2">'
                     f'<title>Rough guide {gl_:,} to {gh_:,}</title></rect>')
    if actual:
        parts.append(f'<circle cx="{x(actual):.0f}" cy="40" r="9" fill="#F3E7CF" stroke="#0B0704" stroke-width="3">'
                     f'<title>Actual {actual:,}</title></circle>')
    key = []
    if actual:
        key.append(f'<span><i class="pk actual"></i>Actual <b>{actual:,}</b></span>')
    if est:
        key.append(f'<span><i class="pk plays"></i>Plays like, rough guide <b>{est["guide_low"]:,} to {est["guide_high"]:,}</b></span>')
    key.append('<span><i class="pk goal"></i>Goal <b>20,000</b></span>')
    return (f'<div class="pbar"><svg viewBox="0 0 600 82" role="img" aria-label="Premier: actual, rough guide and goal">'
            f'{"".join(parts)}</svg><div class="pbkey">{"".join(key)}</div></div>')


def _premier_verdict(actual: int | None, est: dict | None) -> str:
    """One line under the Premier bar: how he plays, and whether his actual rating fits it."""
    if not est:
        return ""
    lo, hi = est["guide_low"], est["guide_high"]
    line = f"The rough guide is the middle half of his {est['games']} rated games."
    if actual:
        if actual > hi:
            line += f" His actual {actual:,} is above that: he hasn't been playing at his rating's level in our games."
        elif actual < lo:
            line += f" His actual {actual:,} is below that, so it should climb if he keeps this up."
        else:
            line += f" His actual {actual:,} is inside it, so it fits how he plays."
    return f'<p class="small muted">{line}</p>'


def _premier_how(est: dict | None, model: dict | None) -> str:
    """The Premier rough guide explained, inside the panel's How this works."""
    if not est or not model:
        return ""
    faceit = est["faceit_guide_low"] if est["faceit_guide_low"] == est["faceit_guide_high"] \
        else f"{est['faceit_guide_low']} to {est['faceit_guide_high']}"
    return ("<p><b>The Premier rough guide.</b> In each of his games we compare his Rating 1.0 and ADR with the "
            f"average player in that lobby, and turn the gap into Premier points. Across all {model['games']} rated "
            f"games ({model['n']} player-games), each 1,000 Premier above the lobby goes with only about "
            f"{model['rating']['slope'] * 1000:.3f} more Rating 1.0 and {model['adr']['slope'] * 1000:.1f} more ADR. "
            "That link is loose, so we show the middle half of his games rather than one number. It reads entry "
            "players high and anchors low, because entries do more damage. Premier itself moves with match results "
            "and includes games we don't have.</p>"
            f"<p>Rough FACEIT level: {faceit}. There's no official link between Premier and FACEIT, so we use "
            f"{escape(insights.FACEIT_GUIDE_SOURCE)} as a rough guide only.</p>")


# How each name is signed on the shirt. A small r at the start doesn't read as an R in the
# handwriting font, so rosso signs with a capital.
SIGNATURES = {"rosso": "Rosso", "sandz": "Sandz"}


def signature(player: dict) -> str:
    return SIGNATURES.get(player["slug"], player["name"].replace("\u272a", "").strip())


def _setup_img(player: dict) -> str:
    """His gaming setup picture, or nothing if there isn't one."""
    slug = player["slug"]
    if not (SETUPS_DIR / f"{slug}.webp").exists():
        return ""
    return (f'<img class="setup" src="../assets/setups/{escape(slug)}.webp" '
            f'alt="{escape(player["name"])}\'s gaming setup" loading="lazy">')


def section_html(player: dict, matches: list[Match], team_matches: list[Match], roster: list[dict],
                 leetify: str | None = None, steam: str | None = None, faceit: str | None = None,
                 cs2tracker: str | None = None) -> str:
    ids = player.get("steamids", [player["steamid"]])
    mine = attributes(matches, ids)
    cw, ct = clutch_record(team_matches, ids)
    team_cl = [clutch_record(team_matches, p.get("steamids", [p["steamid"]])) for p in roster]
    tw, tt = sum(w for w, _ in team_cl), sum(t for _, t in team_cl)
    if not mine:
        return ""
    st = style(team_matches, ids)
    gl = {**role_goals(team_matches, roster), **goals(team_matches, roster)}
    model = insights.premier_model(team_matches)
    est = insights.premier_estimate(team_matches, ids, model)
    actual, _ = insights.latest_premier(team_matches, [player["steamid"]])
    bands = [b for b in gl if gl[b]["attrs"]]
    mission = _band_label(MISSION, MISSION + 4999)
    # Compare with a typical player in his own role first (his CT role, then his T role).
    mine_roles = [_role_label(sd, st[sd]["role"]) for sd in ("CT", "T") if sd in st]
    default = next((r for r in mine_roles if r in bands), mission if mission in bands else (bands[-1] if bands else None))

    def fit(band):
        """How many attributes he matches or beats the goal on."""
        g = gl[band]["attrs"]
        both = [a for a in ORDER if a in g and a in mine]
        return f"{sum(1 for a in both if mine[a] >= g[a] - 0.05)} of {len(both)}"

    rings = "".join(f'<polygon points="{_poly({a: v for a in ORDER})}" class="ring"/>' for v in (2, 4, 6, 8, 10))
    spokes = "".join(f'<line x1="150" y1="150" x2="{_pt(i, 10)[0]:.1f}" y2="{_pt(i, 10)[1]:.1f}" class="spoke"/>'
                     for i in range(len(ORDER)))
    labels = []
    for i, a in enumerate(ORDER):
        lx, ly = _pt(i, 12.3)
        anchor = "middle" if abs(lx - 150) < 10 else "start" if lx > 150 else "end"
        labels.append(f'<text x="{lx:.0f}" y="{ly + 4:.0f}" text-anchor="{anchor}" class="olabel">{escape(a)}</text>')
    dots = "".join(f'<circle cx="{_pt(i, mine[a])[0]:.1f}" cy="{_pt(i, mine[a])[1]:.1f}" r="4" class="odot">'
                   f'<title>{escape(a)}: {mine[a]:.1f}</title></circle>' for i, a in enumerate(ORDER) if a in mine)
    def marks(band):
        out = []
        for i, a in enumerate(ORDER):
            g = gl[band]["attrs"].get(a)
            if g is None:
                continue
            x, y = _pt(i, g)
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" class="gdot"><title>Goal {escape(a)}: {g:.1f}</title></circle>')
        out.insert(0, f'<polygon class="ogoal" points="{_poly(gl[band]["attrs"])}"/>')
        hide = "" if band == default else ' style="display:none"'
        return f'<g class="gmarks" data-band="{escape(band)}"{hide}>{"".join(out)}</g>'
    svg = (f'<svg viewBox="-62 8 424 290" class="octagon" role="img" aria-label="{escape(player["name"])} attributes">'
           f'{rings}{spokes}'
           f'<polygon class="ome" points="{_poly(mine)}"/>{dots}{"".join(marks(b) for b in bands)}'
           f'{"".join(labels)}</svg>')

    rows = []
    for a in ORDER:
        v = mine.get(a)
        g = {b: round(gl[b]["attrs"][a], 1) for b in bands if a in gl[b]["attrs"]}
        rows.append(f'<li><span class="aname">{escape(a)}</span>'
                    f'<span class="aval {_cls(v)}">{"n/a" if v is None else f"{v:.1f}"}</span>'
                    f'<span class="agoal" data-goals=\'{json.dumps(g)}\'>{g.get(default, "")}</span></li>')
    def opt(b, text):
        return (f'<option value="{escape(b)}" data-fit="{fit(b)}"{" selected" if b == default else ""}>{escape(text)} '
                f'({gl[b]["n"]} player-games{", guide only" if gl[b]["n"] < GUIDE_MIN else ""})</option>')
    role_opts = "".join(opt(b, b) for b in bands if b.startswith("Typical"))
    band_opts = "".join(opt(b, f"Players rated {b}") for b in bands if not b.startswith("Typical"))
    opts = (f'<optgroup label="Players in the same role">{role_opts}</optgroup>' if role_opts else "") + \
        (f'<optgroup label="Players at a Premier rating">{band_opts}</optgroup>' if band_opts else "")
    style_html = ""
    if st:
        team_roles = TEAM_ROLES.get(player["slug"], {})

        def side_html(sd):
            d = st[sd]
            want = team_roles.get(sd)
            extra = (f'<span class="teamrole">Team role: <b>{escape(want)}</b>. The demos show him playing as '
                     f'{escape(d["role"].lower())} so far.</span>' if want and want != d["role"] else "")
            return (f'<div class="srole"><span class="sside {sd.lower()}">{sd}</span><b>{escape(d["role"])}</b>'
                    f'<span class="small">{d["games"]} of {d["of"]} games: '
                    f'{escape(roles.ROLE_INFO[(sd, d["role"])])}</span>{extra}</div>')
        sides = "".join(side_html(sd) for sd in ("CT", "T") if sd in st)
        if ct:
            sides += (f'<p class="clutchline">Clutches won: <b>{cw} of {ct}</b> ({round(100 * cw / ct)}%). '
                      f'Team: {tw} of {tt} ({round(100 * tw / tt)}%).</p>')
        style_html = (f'<div class="stylecard pc-{escape(player["slug"])}">'
                      f'<span class="sig" aria-hidden="true">{escape(signature(player))}</span>'
                      f'<span class="shirtwrap" style="--shirt: url(\'../assets/shirts/{escape(player["slug"])}.webp\')">'
                      f'<img class="shirt" src="../assets/shirts/{escape(player["slug"])}.webp" '
                      f'alt="{escape(player["name"])} MOD shirt" loading="lazy"></span><div><h3>Playing style</h3>{sides}'
                      f'<p class="fit">Matches or beats the goal on <b class="fitn">{fit(default) if default else ""}</b> '
                      'attributes</p></div>' + _setup_img(player) + '</div>')
    # Profile links as logo buttons, all one size, coloured by the theme (Treb, 24 Dec 2026).
    btns = "".join(
        f'<a class="linkbtn" href="{escape(url)}" target="_blank" rel="noopener" title="{alt} profile">'
        f'<img src="../assets/links/{logo}.png" alt="{alt} profile" loading="lazy"></a>'
        for logo, alt, url in (("leetify", "Leetify", leetify), ("steam", "Steam", steam),
                               ("faceit", "FACEIT", faceit), ("cs2tracker", "CS2Tracker", cs2tracker)) if url)
    link = f'<span class="linkbtns">{btns}</span>' if btns else ""
    return (
        '<section class="attrs"><div class="attrhead"><h2>Attributes</h2>'
        f'<label class="goalpick">Compare with <select>{opts}</select></label>'
        f'{link}</div>{style_html}'
        f'<div class="attrgrid"><div>{svg}<p class="okey"><i class="ok me"></i>{escape(player["name"])} '
        '<i class="ok goal"></i>Goal</p></div>'
        f'<ul class="attrlist"><li class="ahead"><span>Attribute</span><span>Score</span><span>Goal</span></li>{"".join(rows)}</ul></div>'
        + _premier_bar(actual, est)
        + _premier_verdict(actual, est)
        + '<details class="small"><summary>How this works</summary><p>Each attribute is 1 to 10: where he '
        'ranked in the server in each game, averaged over his games. Only attributes we can measure for every '
        'player are shown; Discipline is in the report card under Strengths and how to improve. The blue goal shape is the average of the other players in our games, '
        'never us: either those who played the same role, or those at a Premier rating. Roles come from where '
        'each player stood and what he did in each round: on CT, staying on one bomb site makes an anchor; on T, '
        'taking the opening duel makes an entry and playing away from the team a lurker. In each team the AWP '
        'goes to whoever held it most. A team role is the role the team gives him, shown when the demos '
        'don\'t show it yet.</p>' + _premier_how(est, model) + '</details></section>'
        + GOAL_SCRIPT)


GOAL_SCRIPT = """<script>
document.querySelectorAll('section.attrs').forEach(function (s) {
  var sel = s.querySelector('.goalpick select'); if (!sel) return;
  sel.addEventListener('change', function () {
    var f = s.querySelector('.fitn'); if (f) f.textContent = sel.selectedOptions[0].dataset.fit;
    s.querySelectorAll('.gmarks').forEach(function (g) { g.style.display = g.dataset.band === sel.value ? '' : 'none'; });
    s.querySelectorAll('.agoal').forEach(function (g) { var v = JSON.parse(g.dataset.goals)[sel.value]; g.textContent = v === undefined ? '' : v.toFixed(1); });
  });
});
</script>"""
