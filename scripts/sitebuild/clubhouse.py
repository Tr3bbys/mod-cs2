"""Clubhouse Stats: the five of us side by side, one measure at a time, with what each one means.

Everything is counted from our own demos:
- Round rows (every team game): K/D, damage, opening duels, man up and man down.
- Saved game copies (reports/gamedata, the games that have one): trading and the bomb. These
  need every player's position and each kill's exact moment, which only the saved copies hold.
Stand-ins count as teammates (they can trade us and we can trade them) but get no bar.
"""

from collections import defaultdict
from html import escape
from math import dist

from . import charts, insights
from .data import Match

NEARBY_UNITS = 1000          # about 25 metres: close enough to swing for a trade
TRADE_WINDOW_SECONDS = 5.0   # same window the parser uses for trade kills
SAMPLE_MIN = 20              # under this many games a bar is a guide only
MIN_EVENTS = 15              # a style reading needs at least this many events behind it


def _short(name: str) -> str:
    """'Sy \u272a' -> 'Sy'."""
    return name.replace("\u272a", "").strip()


ASSETS = __import__("pathlib").Path(__file__).resolve().parent / "assets"


def logo_src(slug: str, base: str) -> str | None:
    """His small badge: his team shirt, or his logo if there's no shirt."""
    if (ASSETS / "shirts" / f"{slug}-small.webp").exists():
        return f"{base}assets/shirts/{slug}-small.webp"
    name = f"player-{slug}-small.png"
    return f"{base}assets/{name}" if (ASSETS / name).exists() else None


def _logo(slug: str, base: str) -> str:
    src = logo_src(slug, base)
    return f'<img src="{src}" alt="" class="clublogo pglow pc-{slug}">' if src else ""


class _Tally:
    """num/den per (metric, side, slug), plus games per slug per source."""

    def __init__(self):
        self.n = defaultdict(int)
        self.d = defaultdict(int)
        self.games = {"rows": defaultdict(int), "saved": defaultdict(int)}

    def add(self, metric, side, slug, num, den=1):
        self.n[(metric, side, slug)] += num
        self.d[(metric, side, slug)] += den


def _slug_of(roster: list[dict]) -> dict[str, str]:
    return {sid: p["slug"] for p in roster for sid in p["steamids"]}


def _from_rows(matches: list[Match], roster: list[dict], t: _Tally) -> None:
    slug_of = _slug_of(roster)
    for m in matches:
        side_rows = insights._side_rows(m)
        by_round = defaultdict(list)
        for sid, rows in side_rows:
            for r in rows:
                by_round[r["round"]].append((sid, r))
        seen = set()
        for sid, rows in side_rows:
            slug = slug_of.get(sid)
            if not slug or not rows:
                continue
            seen.add(slug)
            for r in rows:
                side = r["side"]
                won = bool(r.get("won"))
                t.add("rounds", side, slug, 1)
                t.add("kd", side, slug, r.get("kills") or 0, 1 if r.get("died") else 0)
                t.add("adr", side, slug, r.get("damage") or 0, 1)
                od = r.get("opening_duel")
                t.add("open_attempt", side, slug, 1 if od in ("won", "lost") else 0, 1)
                if od in ("won", "lost"):
                    t.add("open_success", side, slug, 1 if od == "won" else 0, 1)
                if od == "lost":
                    t.add("open_traded", side, slug, 1 if r.get("traded") else 0, 1)
                    t.add("first_death_him", "Both", slug, 1 if won else 0, 1)
                elif od == "won":
                    t.add("first_kill_him", "Both", slug, 1 if won else 0, 1)
                others = [o for osid, o in by_round[r["round"]] if osid != sid]
                if od != "lost" and any(o.get("opening_duel") == "lost" for o in others):
                    t.add("first_death_mate", "Both", slug, 1 if won else 0, 1)
        for slug in seen:
            t.games["rows"][slug] += 1


def _saved_copy(match: Match):
    stem = match.stats_path.name.replace("_stats.json", "")
    folder = match.stats_path.parent / "gamedata" / stem
    need = ["event_player_death.parquet", "event_player_hurt.parquet", "ticks.parquet", "meta.json"]
    if not all((folder / f).exists() for f in need):
        return None
    return folder


def _from_saved(matches: list[Match], roster: list[dict], t: _Tally) -> None:
    import json
    import pandas as pd
    slug_of = _slug_of(roster)
    for m in matches:
        folder = _saved_copy(m)
        if folder is None:
            continue
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        window = int(TRADE_WINDOW_SECONDS * meta.get("tickrate", 64))
        rounds = [(int(r["n"]), int(r["start"]), int(r["end"])) for r in meta["rounds"]]

        def round_of(tick):
            for n, s, e in rounds:
                if s <= tick <= e:
                    return n
            return None

        side_rows = insights._side_rows(m)
        ours = {str(sid) for sid, _ in side_rows}
        row_at = {(str(sid), r["round"]): r for sid, rows in side_rows for r in rows}
        deaths = pd.read_parquet(folder / "event_player_death.parquet")
        hurts = pd.read_parquet(folder / "event_player_hurt.parquet",
                                columns=["tick", "attacker_steamid", "user_steamid"])
        for df in (deaths, hurts):
            for c in ("attacker_steamid", "user_steamid"):
                df[c] = df[c].astype(str)
        death_ticks = set(int(x) for x in deaths["tick"])
        ticks = pd.read_parquet(folder / "ticks.parquet", columns=["tick", "steamid", "X", "Y", "Z", "is_alive"])
        ticks = ticks[ticks["tick"].isin(death_ticks)]
        pos = defaultdict(dict)
        for row in ticks.itertuples(index=False):
            if row.is_alive:
                pos[int(row.tick)][str(row.steamid)] = (row.X, row.Y, row.Z)
        hurt_by = defaultdict(list)
        for h in hurts.itertuples(index=False):
            hurt_by[(h.attacker_steamid, h.user_steamid)].append(int(h.tick))
        kill_by = defaultdict(list)
        died_at = defaultdict(list)
        for d in deaths.itertuples(index=False):
            kill_by[(d.attacker_steamid, d.user_steamid)].append(int(d.tick))
            died_at[d.user_steamid].append(int(d.tick))

        # Trading
        for d in deaths.itertuples(index=False):
            victim, killer, tick = d.user_steamid, d.attacker_steamid, int(d.tick)
            if victim not in ours or killer in ours or killer in ("", "None", "nan", "0"):
                continue
            n = round_of(tick)
            here = pos.get(tick, {})
            vpos = here.get(victim) or (d.user_X, d.user_Y, d.user_Z)
            near = [p for p, xyz in here.items() if p in ours and p != victim and dist(xyz, vpos) <= NEARBY_UNITS]

            def did(p, table):
                return any(tick < x <= tick + window for x in table.get((p, killer), []))

            for p in near:
                slug, r = slug_of.get(p), row_at.get((p, n))
                if not slug or not r:
                    continue
                tried = did(p, hurt_by) or did(p, kill_by)
                t.add("trade_chance", r["side"], slug, 1, 0)
                t.add("trade_attempt", r["side"], slug, 1 if tried else 0, 1)
                if tried:
                    t.add("trade_success", r["side"], slug, 1 if did(p, kill_by) else 0, 1)
            vslug, vr = slug_of.get(victim), row_at.get((victim, n))
            if vslug and vr and near:
                traded = any(did(p, kill_by) for p in ours if p != victim)
                t.add("traded_chance", vr["side"], vslug, 1, 0)
                t.add("traded_success", vr["side"], vslug, 1 if traded else 0, 1)

        # The bomb
        plants_path = folder / "event_bomb_planted.parquet"
        plants = pd.read_parquet(plants_path) if plants_path.exists() else pd.DataFrame()
        planted_round = {}
        for pl in plants.itertuples(index=False):
            n = round_of(int(pl.tick))
            if n is not None and n not in planted_round:
                planted_round[n] = (int(pl.tick), str(pl.user_steamid) in ours)
        seen = set()
        for sid, rows in side_rows:
            slug = slug_of.get(sid)
            if not slug:
                continue
            seen.add(slug)
            for r in rows:
                n, side = r["round"], r["side"]
                start = next((s for rn, s, _ in rounds if rn == n), None)
                if side == "T":
                    t.add("alive_for_plant", "T", slug, 0, 1)
                if n not in planted_round or start is None:
                    continue
                ptick, by_us = planted_round[n]
                alive = not any(start <= x < ptick for x in died_at.get(str(sid), []))
                if not alive:
                    continue
                if side == "T" and by_us:
                    t.add("alive_for_plant", "T", slug, 1, 0)
                    t.add("afterplant", "T", slug, 1 if r.get("won") else 0, 1)
                elif side == "CT" and not by_us:
                    t.add("retake", "CT", slug, 1 if r.get("won") else 0, 1)
        for slug in seen:
            t.games["saved"][slug] += 1
        # Per-round denominators for chances, from the rounds each player played in saved games.
        for sid, rows in side_rows:
            slug = slug_of.get(sid)
            if slug:
                for r in rows:
                    t.add("trade_chance", r["side"], slug, 0, 1)
                    t.add("traded_chance", r["side"], slug, 0, 1)


# Each measure: key, sides, title, unit, source, what it means, what high and low say.
MEASURES = [
    ("impact", "kd", ("CT", "T"), "K/D", "ratio", "rows",
     "Kills divided by deaths on that side.",
     "Above 1 means he kills more than he dies there. A big gap between his CT and T numbers shows which side suits him."),
    ("impact", "adr", ("CT", "T"), "Damage per round", "num", "rows",
     "Average damage he does to the other team each round on that side.",
     "The plainest measure of how much he hurts them. Entries and stars sit high; anchors and supports sit lower."),
    ("opening", "open_attempt", ("CT", "T"), "First fights taken", "pct", "rows",
     "Share of his rounds where he is in the first duel of the round, killing or dying.",
     "High means he plays the aggressive spots and goes looking for the first contact. Low means he holds back: an anchor, a second man or a lurker."),
    ("opening", "open_success", ("CT", "T"), "First fights won", "pct", "rows",
     "When he is in the first duel, how often he wins it.",
     "High means his aggression pays off. Low with a high number of first fights taken means he is giving the other team a free start."),
    ("opening", "open_traded", ("CT", "T"), "Traded after losing the first fight", "pct", "rows",
     "When he dies in the first duel, how often a teammate kills his killer within five seconds.",
     "High means someone is right behind him. Low means he is first in on his own, so losing that duel puts us a player down for nothing."),
    ("manup", "first_kill_him", ("Both",), "Rounds won after his first kill", "pct", "rows",
     "When he gets the first kill of the round, how often we go on to win it.",
     "High means we turn his opening kills into rounds."),
    ("manup", "first_death_him", ("Both",), "Rounds won after he dies first", "pct", "rows",
     "When he is the first of us to die, how often we still win the round.",
     "High means his early death costs us little, often because the space he took or the information he gave was worth it. Low means the round usually goes with him."),
    ("manup", "first_death_mate", ("Both",), "Rounds won after a teammate dies first", "pct", "rows",
     "When one of the others dies first and he is still alive, how often we win the round.",
     "High means he helps us recover from losing a player: a trader, a clutch player or a good retake player."),
    ("trading", "trade_chance", ("CT", "T"), "Trade chances per round", "rate", "saved",
     "How often a teammate dies within about 25 metres of him while he is alive.",
     "High means he plays close to the team. Low means he often plays on his own: a lurker, an AWPer or a site anchor."),
    ("trading", "trade_attempt", ("CT", "T"), "Swings for the trade", "pct", "saved",
     "When a teammate dies near him, how often he hits or kills the killer within five seconds.",
     "High means he reacts and goes for the trade. Low means he often stays put or is too far round a corner to swing."),
    ("trading", "trade_success", ("CT", "T"), "Trades completed", "pct", "saved",
     "When he swings for a trade, how often he gets the kill.",
     "High means his trades land. Low means the swing is late or the angle is wrong."),
    ("trading", "traded_chance", ("CT", "T"), "Dies with a teammate close", "rate", "saved",
     "How often he dies with a teammate within about 25 metres, per round.",
     "High means he fights near the team. Low means he dies away from us."),
    ("trading", "traded_success", ("CT", "T"), "Gets traded", "pct", "saved",
     "When he dies with a teammate close, how often that teammate kills his killer within five seconds.",
     "This is about the team as much as him. High means the players around him are ready to trade."),
    ("bomb", "afterplant", ("T",), "After the plant", "pct", "saved",
     "Rounds we win once we plant, counting only rounds where he was alive at the plant.",
     "High means he holds the planted bomb well: good positions, patience and utility."),
    ("bomb", "alive_for_plant", ("T",), "Alive for our plant", "pct", "saved",
     "Share of his T rounds where we planted while he was still alive.",
     "High means he is usually part of the site take. Low means he often dies before the bomb goes down."),
    ("bomb", "retake", ("CT",), "Retakes won", "pct", "saved",
     "Rounds we win after they plant, counting only rounds where he was alive at the plant.",
     "High means he wins rounds after the site has fallen: patience, utility and playing with the team."),
]

TABS = [("impact", "Impact"), ("opening", "Opening duels"), ("manup", "Man up, man down"),
        ("trading", "Trading"), ("bomb", "The bomb")]

# Style readings: (metric, side, text if well above our average, text if well below).
READINGS = [
    ("open_attempt", "CT", "takes the first fight on CT much more than most of us: an aggressive CT player",
     "takes the first fight on CT much less than most of us: he holds and waits for them"),
    ("open_attempt", "T", "is one of our entries on T: he takes the first fight more than most of us",
     "takes the first fight on T less than most of us: he comes in behind the entry"),
    ("open_success", "CT", "wins his CT first fights more often than most of us",
     "loses more of his CT first fights than most of us"),
    ("open_success", "T", "wins his T first fights more often than most of us",
     "loses more of his T first fights than most of us"),
    ("open_traded", "T", "is traded more often than most of us when he loses a T first fight",
     "is traded less often than most of us when he loses a T first fight"),
    ("trade_chance", "T", "is near a teammate who dies on T more often than most of us: he plays with the pack",
     "is near a teammate who dies on T less often than most of us: he plays further from the pack"),
    ("trade_chance", "CT", "is near a teammate who dies on CT more often than most of us",
     "is near a teammate who dies on CT less often than most of us: he holds his own area"),
    ("trade_attempt", "CT", "swings for the trade on CT more than most of us",
     "swings for the trade on CT less than most of us"),
    ("trade_attempt", "T", "swings for the trade on T more than most of us",
     "swings for the trade on T less than most of us"),
    ("traded_success", "T", "gets traded on T more than most of us", "gets traded on T less than most of us"),
    ("afterplant", "T", "does better after the plant than most of us", "does worse after the plant than most of us"),
    ("retake", "CT", "wins more retakes than most of us", "wins fewer retakes than most of us"),
    ("first_death_him", "Both", "costs us less than most of us when he dies first",
     "costs us more than most of us when he dies first"),
    ("adr", "T", "does more damage on T than most of us", "does less damage on T than most of us"),
    ("adr", "CT", "does more damage on CT than most of us", "does less damage on CT than most of us"),
]


_CACHE: dict = {}


def compute(matches: list[Match], roster: list[dict]) -> dict:
    key = (tuple(m.match_id for m in matches), tuple(p["slug"] for p in roster))
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = _compute(matches, roster)
    return _CACHE[key]


def _compute(matches: list[Match], roster: list[dict]) -> dict:
    t = _Tally()
    _from_rows(matches, roster, t)
    _from_saved(matches, roster, t)
    out = {"games": t.games, "saved_games": sum(1 for m in matches if _saved_copy(m) is not None),
           "all_games": len(matches), "values": {}, "avg": {}}
    for _, key, sides, *_ in MEASURES:
        for side in sides:
            nums = dens = 0
            for p in roster:
                n, d = t.n[(key, side, p["slug"])], t.d[(key, side, p["slug"])]
                out["values"][(key, side, p["slug"])] = (n / d if d else None, n, d)
                nums, dens = nums + n, dens + d
            out["avg"][(key, side)] = nums / dens if dens else None
    return out


def _fmt(v, unit):
    if v is None:
        return "no data"
    if unit == "pct":
        return f"{round(100 * v)}%"
    if unit == "ratio":
        return f"{v:.2f}"
    if unit == "rate":
        return f"{v:.2f}"
    return f"{v:.1f}"


def _counts(n, d, unit):
    if unit in ("pct",):
        return f"{n} of {d}"
    if unit == "ratio":
        return f"{n} kills, {d} deaths"
    if unit == "rate":
        return f"{n} in {d} rounds"
    return f"{d} rounds"


UNIT = {m[1]: m[4] for m in MEASURES}


def readings(res: dict, roster: list[dict]) -> dict[str, list[str]]:
    """Up to four style lines per player, the measures where he is furthest from our average,
    each ending with his number and ours."""
    out = {}
    for p in roster:
        found = []
        for key, side, hi, lo in READINGS:
            v, n, d = res["values"][(key, side, p["slug"])]
            avg = res["avg"][(key, side)]
            if v is None or not avg or d < MIN_EVENTS:
                continue
            rel = v / avg - 1
            if abs(rel) >= 0.2:
                txt = hi if rel > 0 else lo
                txt = txt[:1].upper() + txt[1:]
                found.append((abs(rel), f"{txt} ({_fmt(v, UNIT[key])}, MOD average {_fmt(avg, UNIT[key])})"))
        found.sort(reverse=True)
        out[p["slug"]] = [txt for _, txt in found[:4]]
    return out


def _chart_block(res, roster, key, side, title, unit, source, meaning, says) -> str:
    colour = {"CT": charts.CT_BLUE, "T": charts.T_GOLD}.get(side, charts.ACCENT)
    avg = res["avg"][(key, side)]
    bars, table = [], []
    for p in roster:
        v, n, d = res["values"][(key, side, p["slug"])]
        games = res["games"][source][p["slug"]]
        guide = games < SAMPLE_MIN
        name = _short(p["name"])
        bars.append((name, v, f"{name}: {_fmt(v, unit)} ({_counts(n, d, unit)}, {games} games)", guide,
                     logo_src(p["slug"], "")))
        table.append(f"<tr><td>{escape(name)}</td><td>{_fmt(v, unit)}</td><td>{escape(_counts(n, d, unit))}</td>"
                     f"<td>{games}{' (guide only)' if guide else ''}</td></tr>")
    vals = [b[1] for b in bars if b[1] is not None]
    if not vals:
        return ""
    ranked = sorted(((b[1], b[0]) for b in bars if b[1] is not None), reverse=True)
    top, bottom = ranked[0], ranked[-1]
    side_txt = {"CT": "CT side", "T": "T side"}.get(side, "Both sides")
    summary = (f"Highest: {escape(top[1])} ({_fmt(top[0], unit)}). Lowest: {escape(bottom[1])} "
               f"({_fmt(bottom[0], unit)}). MOD average: {_fmt(avg, unit)}.")
    hi = max(vals + [avg or 0])
    max_val = 1.0 if unit == "pct" else hi * 1.15
    svg = charts.hbar_chart(bars, avg, max_val, colour, lambda x: _fmt(x, unit), f"{title}, {side_txt}")
    return (f'<div class="clubchart"><p class="clubside" style="color:{colour}">{side_txt}</p>'
            f"<h3>{escape(title)}</h3>{svg}"
            f'<p class="clubsum">{summary}</p>'
            f"<p><b>What it means:</b> {escape(meaning)}</p><p><b>What it says:</b> {escape(says)}</p>"
            f"<details><summary>The numbers</summary><div class=\"tablewrap\"><table><thead><tr><th>Player</th>"
            f"<th>Value</th><th>Count</th><th>Games</th></tr></thead><tbody>{''.join(table)}</tbody></table></div>"
            f"</details></div>")


def body(matches: list[Match], roster: list[dict]) -> str:
    res = compute(matches, roster)
    reads = readings(res, roster)
    cards = []
    for p in roster:
        lines = reads[p["slug"]]
        name = _short(p["name"])
        txt = ("".join(f"<li>{escape(l)}.</li>" for l in lines) if lines
                else "<li>Close to our average on every measure here.</li>")
        cards.append(f'<div class="clubcard"><h3 class="clubname">{_logo(p["slug"], "")}'
                     f'<a class="pc-{p["slug"]}" href="players/{p["slug"]}.html">{escape(name)}</a></h3>'
                     f'<ul>{txt}</ul></div>')
    intro = (
        "<h1>Clubhouse Stats</h1>"
        "<p>The five of us side by side, one measure at a time. Each chart says what the measure means and "
        "what a high or low number says about how a player plays. The dashed line on each chart is the MOD average "
        "for the five of us.</p>"
        f"<p>Kills, damage, opening duels and man up or down cover all {res['all_games']} team games. Trading "
        f"and the bomb need each player's exact position when a kill happens, which we have for "
        f"{res['saved_games']} of the {res['all_games']} games. A bar marked <i>guide only</i> rests on fewer "
        f"than {SAMPLE_MIN} games. Stand-ins count as teammates but get no bar.</p>"
    )
    style = ('<section><h2>How each of us plays</h2><p>Picked out automatically: the measures where each player is '
             'furthest from our average.</p><div class="clubcards">' + "".join(cards) + "</div></section>")
    inputs, labels, panels, css = [], [], [], []
    for i, (tab, label) in enumerate(TABS):
        tid = f"club-{tab}"
        inputs.append(f'<input type="radio" name="clubtabs" id="{tid}" class="tabradio"{" checked" if i == 0 else ""}>')
        labels.append(f'<label for="{tid}" class="tablabel">{escape(label)}</label>')
        blocks = [_chart_block(res, roster, key, side, title, unit, source, meaning, says)
                  for t_, key, sides, title, unit, source, meaning, says in MEASURES if t_ == tab
                  for side in sides]
        panels.append(f'<div class="tabpanel p-{tab}"><div class="clubgrid">{"".join(blocks)}</div></div>')
        css.append(f"#{tid}:checked ~ .tabpanels .p-{tab} {{ display: block; }}"
                   f" #{tid}:checked ~ .tablabels label[for={tid}] {{ color: #FFFFFF; border-color: var(--cyan); }}")
    tabs = (f"<section><h2>The charts</h2><style>{' '.join(css)}</style><div class=\"tabs\">" + "".join(inputs)
            + '<div class="tablabels">' + "".join(labels) + "</div>"
            + '<div class="tabpanels">' + "".join(panels) + "</div></div></section>")
    open_tab = ("<script>(function(){var t=document.getElementById(location.hash.slice(1));"
                "if(t&&t.classList.contains('tabradio')){t.checked=true;}})();</script>")
    return intro + style + tabs + open_tab


def player_section(player: dict, matches: list[Match], roster: list[dict]) -> str:
    """The Clubhouse readings for one player, for his profile page."""
    res = compute(matches, roster)
    lines = readings(res, roster)[player["slug"]]
    items = ("".join(f"<li>{escape(l)}.</li>" for l in lines) if lines
             else "<li>Close to our average on every Clubhouse measure.</li>")
    return ('<section><h2>Clubhouse readings</h2><p>Where he is furthest from the MOD average for the five of us, '
            f'picked out from our team games. <a href="../clubhouse.html">See every chart on the Clubhouse page.</a></p>'
            f"<ul>{items}</ul></section>")
