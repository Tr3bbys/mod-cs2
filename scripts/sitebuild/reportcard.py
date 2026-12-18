"""Report card: grades a player's game by area, against everyone in the same server.

Every metric is ranked among the players it can be measured for in that game and
turned into a 1-10 score, the same way as the server placing (10 = best, ties
share the better score). An area's score is the average of its metric scores. A
player's overall card is the average of his per-game area scores.

Most areas compare against all 10 players in the server. "Discipline" needs
per-round detail the demos only give for our side, so it compares against the
five players on MOD's side that game.
"""

from .data import Match
from . import insights

STRONG = 7.0   # area score at or above this: a strength
WEAK = 4.0     # at or below this: an area to work on

EARLY = insights.EARLY_DEATH_SECONDS


def _aim(p, key):
    """An aim percentage, or None for games recorded before aim details existed, or with
    too few shots (under 20) to mean anything."""
    a = p.get("aim") or {}
    return a.get(key) if (a.get("shots") or 0) >= 20 else None


def _per_round(x, p):
    r = p.get("rounds_played") or 0
    return x / r if r else None


def _mk_points(p):
    rp = insights.rating_parts(p)
    return rp["points"] if rp else 0


# (area, note, [(metric label, fn(row) -> value or None, higher_is_better, fmt)])
LOBBY_AREAS = [
    ("Firepower", "", [
        ("ADR", lambda p: p.get("adr"), True, "{:.0f}"),
        ("Kills per round", lambda p: _per_round(p["kills"], p), True, "{:.2f}"),
        ("Multi-kill points per round", lambda p: _per_round(_mk_points(p), p), True, "{:.2f}"),
    ]),
    ("Opening duels", "", [
        ("Opening duels won minus lost, per round",
         lambda p: _per_round(p["opening_wins"] - p["opening_losses"], p), True, "{:.2f}"),
    ]),
    ("Trading", "", [
        ("Trade kills per round", lambda p: _per_round(p["trade_kills"], p), True, "{:.2f}"),
        ("Share of his deaths that were traded",
         lambda p: 100 * p["traded_deaths"] / p["deaths"] if p["deaths"] else None, True, "{:.0f}%"),
    ]),
    ("Utility", "", [
        ("Utility damage per round",
         lambda p: _per_round((p.get("utility") or {}).get("utility_damage", 0), p), True, "{:.1f}"),
        ("Enemies flashed per round",
         lambda p: _per_round((p.get("utility") or {}).get("enemies_flashed", 0), p), True, "{:.2f}"),
        ("Teammates flashed per round",
         lambda p: _per_round((p.get("utility") or {}).get("teammates_flashed", 0), p), False, "{:.2f}"),
    ]),
    ("Staying alive", "", [
        ("KAST", lambda p: p.get("kast_pct"), True, "{:.0f}%"),
        ("Rounds survived",
         lambda p: 100 * (p["rounds_played"] - p["deaths"]) / p["rounds_played"]
         if p.get("rounds_played") else None, True, "{:.0f}%"),
    ]),
    ("Aim",
     "Older games only record headshot %, which is a weak guide on its own. Games added "
     "after 16 December 2026 also record accuracy, head hits, first-shot accuracy and "
     "shots on the move.", [
        ("Headshot % (of kills)", lambda p: p.get("headshot_pct") if p.get("kills") else None, True, "{:.0f}%"),
        ("Accuracy (shots that hit an enemy)", lambda p: _aim(p, "accuracy_pct"), True, "{:.0f}%"),
        ("Hits to the head", lambda p: _aim(p, "head_hit_pct"), True, "{:.0f}%"),
        ("First-shot accuracy", lambda p: _aim(p, "first_shot_pct"), True, "{:.0f}%"),
        ("Shots fired on the move", lambda p: _aim(p, "moving_shot_pct"), False, "{:.0f}%"),
    ]),
]


def _rounds_rows(d: dict) -> list[dict]:
    return d.get("rounds") or []


def _early_untraded_share(d):
    rows = _rounds_rows(d)
    deaths = [r for r in rows if r.get("died")]
    if not deaths:
        return None
    n = sum(1 for r in deaths if r.get("death_time_s") is not None
            and r["death_time_s"] <= EARLY and r.get("traded") is False)
    return 100 * n / len(deaths)


def _zero_damage_death_share(d):
    rows = _rounds_rows(d)
    return 100 * sum(1 for r in rows if r.get("died") and not r.get("damage")) / len(rows) if rows else None


SIDE_AREAS = [
    ("Discipline", "Compared with the five players on MOD's side only: the demos give per-round "
     "detail for our side, not the opponents'.", [
        ("Deaths in the first 30 seconds that nobody traded (share of deaths)", _early_untraded_share,
         False, "{:.0f}%"),
        ("Rounds died without doing damage", _zero_damage_death_share, False, "{:.0f}%"),
    ]),
]

AREA_NAMES = [a[0] for a in LOBBY_AREAS + SIDE_AREAS]

# Plain-English meaning of each area, and one practical way to improve it.
AREA_INFO = {
    "Firepower": ("Damage and kills per round, and rounds where you get more than one kill.",
                  "Take fights you can win: pre-aim common spots, flash before you peek, and avoid "
                  "50/50 duels on your own."),
    "Opening duels": ("Whether you win or lose the first fight of the round. More wins than losses "
                      "scores higher; not taking them at all sits in the middle.",
                      "If you're not the entry, leave the first fight to someone else. If you are, "
                      "go in with a flash and a teammate ready to trade."),
    "Trading": ("How often you kill the player who has just killed a teammate, and how often your "
                "own deaths get traded.",
                "Play in pairs: stay close enough to swing straight after your teammate goes down."),
    "Utility": ("Grenade damage, enemies blinded and teammates blinded (fewer is better).",
                "Learn two or three set flashes and molotovs for each map, and call your flashes "
                "before you throw them."),
    "Staying alive": ("KAST (rounds where you got a kill or assist, survived, or were traded) and how "
                      "often you survive the round.",
                      "Don't chase kills once the round is decided, and save your gun when the round "
                      "can't be won."),
    "Discipline": ("Early deaths that nobody traded, and rounds where you died without doing any "
                   "damage. Compared with our side only.",
                   "In the first 30 seconds, only take fights you've been set up for, and stay near "
                   "a teammate so a death can be traded."),
    "Aim": ("How well you shoot: headshots, how many shots hit, whether your first shot "
            "lands, and how often you shoot while still moving (fewer is better). Older games "
            "only have headshot %.",
            "Stop before you shoot (counter-strafe), keep your crosshair at head height, and warm "
            "up with aim maps or deathmatch."),
}


def _scores(values: dict[str, float], higher: bool) -> dict[str, float]:
    """sid -> 1-10 score by rank among those with a value (ties share the better score)."""
    vals = {s: v for s, v in values.items() if v is not None}
    n = len(vals)
    out = {}
    for s, v in vals.items():
        better = sum(1 for o in vals.values() if (o > v if higher else o < v))
        out[s] = 10.0 if n == 1 else 1 + 9 * (n - 1 - better) / (n - 1)
    return out


def _side_detail(match: Match) -> dict[str, dict]:
    s = match.summary
    out = {s["treb"]["steamid"]: dict(s["treb"], rounds=s["rounds"])}
    for d in s.get("teammates_detail", {}).values():
        out[d["steamid"]] = d
    return out


def match_card(match: Match, steamids) -> dict | None:
    """{area: {"score": float, "metrics": [(label, value str, lobby avg str)], "note": str}}
    for the player's game, or None if he didn't play it."""
    ids = set(steamids)
    sb = match.summary["scoreboard"]
    everyone = {p["steamid"]: p for p in sb["my_team"] + sb["opponents"]}
    sid = next((s for s in everyone if s in ids), None)
    if sid is None:
        return None
    side = _side_detail(match)
    card = {}
    for areas, pool in ((LOBBY_AREAS, everyone), (SIDE_AREAS, side)):
        for name, note, metrics in areas:
            if sid not in pool:
                continue
            scores, shown = [], []
            for label, fn, higher, fmt in metrics:
                values = {s: fn(p) for s, p in pool.items()}
                sc = _scores(values, higher)
                if sid in sc:
                    scores.append(sc[sid])
                    others = [v for v in values.values() if v is not None]
                    avg = sum(others) / len(others)
                    avg = 0.0 if abs(avg) < 0.005 else avg
                    shown.append((label, fmt.format(values[sid]), fmt.format(avg)))
            if scores:
                card[name] = {"score": sum(scores) / len(scores), "metrics": shown, "note": note,
                              "measures": len(scores)}
    return card


def career_card(matches: list[Match], steamids) -> dict:
    """{area: {"score": average area score, "games": n, "note": str}} across his games."""
    acc: dict[str, list[float]] = {}
    measures: dict[str, int] = {}
    notes = {a[0]: a[1] for a in LOBBY_AREAS + SIDE_AREAS}
    for m in matches:
        card = match_card(m, steamids)
        for area, v in (card or {}).items():
            acc.setdefault(area, []).append(v["score"])
            measures[area] = max(measures.get(area, 0), v["measures"])
    return {a: {"score": sum(v) / len(v), "games": len(v), "note": notes[a], "measures": measures[a]}
            for a in AREA_NAMES if (v := acc.get(a))}


def overall(card: dict) -> float | None:
    """The overall score: a plain average of the areas on the card, every area counted equally."""
    if not card:
        return None
    return sum(v["score"] for v in card.values()) / len(card)


def verdict(score: float) -> str:
    if score >= STRONG:
        return "Strong"
    if score <= WEAK:
        return "Work on"
    return "Average"


def strengths_and_work_ons(card: dict, k: int = 2) -> tuple[list[str], list[str]]:
    """The player's k best and k weakest areas (relative to his own card).
    Aim is left out while it's headshot % alone: too weak a measure to coach from."""
    ranked = sorted((a for a in card if not (a == "Aim" and card[a].get("measures", 1) < 2)),
                    key=lambda a: -card[a]["score"])
    k = min(k, len(ranked) // 2)
    return ranked[:k], ranked[::-1][:k]


def top_stats(matches: list[Match], steamids, n: int = 5, min_games: int = insights.SAMPLE_MIN) -> list[dict]:
    """His best measures against everyone in his games (both teams), best first.

    For each game he played, the share of the other players in that server he beat on the
    measure (a tie counts as half). "pct" is the average of those shares. Only measures
    recorded in at least min_games of his games count."""
    ids = set(steamids)
    acc: dict[str, dict] = {}
    for m in matches:
        sb = m.summary["scoreboard"]
        everyone = {p["steamid"]: p for p in sb["my_team"] + sb["opponents"]}
        sid = next((s for s in everyone if s in ids), None)
        if sid is None:
            continue
        for area, _note, metrics in LOBBY_AREAS:
            for label, fn, higher, fmt in metrics:
                mine = fn(everyone[sid])
                others = [v for s, p in everyone.items() if s != sid for v in [fn(p)] if v is not None]
                if mine is None or not others:
                    continue
                beat = sum(1.0 if (mine > v if higher else mine < v) else 0.5 if mine == v else 0.0
                           for v in others)
                d = acc.setdefault(label, {"area": area, "label": label, "fmt": fmt, "higher": higher,
                                           "mine": [], "avg": [], "pct": []})
                d["mine"].append(mine)
                d["avg"].append(sum(others) / len(others))
                d["pct"].append(100 * beat / len(others))
    out = []
    for d in acc.values():
        if len(d["pct"]) < min_games:
            continue
        out.append({"area": d["area"], "label": d["label"], "games": len(d["pct"]),
                    "mine": d["fmt"].format(sum(d["mine"]) / len(d["mine"])),
                    "avg": d["fmt"].format(sum(d["avg"]) / len(d["avg"])),
                    "pct": sum(d["pct"]) / len(d["pct"]), "higher": d["higher"]})
    out.sort(key=lambda d: -d["pct"])
    return out[:n]
