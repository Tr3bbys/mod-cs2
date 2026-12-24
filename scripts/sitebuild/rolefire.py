"""Firepower and Opening duels by role (Treb, 24 Dec 2026).

The report card scores these against all ten players in the server, whatever job they had. Here
each side of each game is scored only against players who are not us and who played the same role
on the same side (from roles.py), so an anchor is judged against other anchors and an entry, who
takes the first fight on purpose, against other entries.

Per side, from the saved game data:
  Firepower      damage a round (capped at the health the victim had, so no overkill) and kills a round
  Opening duels  first-kill wins minus losses a round, the same measure as the report card
Each input is placed among the same-role pool (0 to 1); they are averaged onto the 1 to 10 scale,
so 5.5 is a typical player in that role."""
from __future__ import annotations

import bisect
from collections import defaultdict
from html import escape

from . import reportcard, roles
from .data import Match

MIN_SIDE_ROUNDS = 5   # rounds on a side before that side counts
JUDGE_MIN = 5         # games in a role before a score is shown
GUIDE_MIN = 20        # games in a role before it is more than a guide
POOL_MIN = 10         # other players in a role before anyone is compared with them
SIDES = {2: "T", 3: "CT"}
UTILITY_WEAPONS = {"hegrenade", "inferno", "molotov", "incgrenade"}   # as parse_demo.py
ROLE_TEXT = {"Anchor": "Holds a bomb site", "Rotator": "Moves between sites", "AWPer": "Plays with the AWP",
             "Entry": "First in", "Support": "Plays with the pack", "Lurker": "Plays alone"}

_STATS: dict[str, dict | None] = {}
_FIRE: dict[str, dict] = {}


def side_stats(m: Match) -> dict | None:
    """{(steamid, side): {"rounds", "adr", "kpr"}} for every player, or None without game data."""
    if m.match_id in _STATS:
        return _STATS[m.match_id]
    d = roles._gamedata(m)
    if d is None:
        _STATS[m.match_id] = None
        return None
    import pandas as pd
    rs = pd.read_parquet(d / "event_round_start.parquet").sort_values("tick")
    starts, nums = list(rs["tick"]), list(rs["round"])

    def rnd(t):
        i = bisect.bisect_right(starts, t) - 1
        return nums[i] if i >= 0 else None

    ticks = pd.read_parquet(d / "ticks.parquet", columns=["tick", "steamid", "team_num"])
    ticks = ticks[ticks["team_num"].isin([2, 3])].copy()
    ticks["round"] = ticks["tick"].map(rnd)
    ticks["steamid"] = ticks["steamid"].astype(str)
    side_of = ticks.groupby(["round", "steamid"])["team_num"].agg(lambda s: s.mode().iat[0]).reset_index()
    side_of["side"] = side_of["team_num"].map(SIDES)
    rounds = side_of.groupby(["steamid", "side"]).size().to_dict()

    def enemy(df):
        df = df[df["attacker_steamid"].notna()]
        if "user_team_num" in df:
            df = df[df["attacker_team_num"] != df["user_team_num"]]
        df = df.copy()
        df["attacker_steamid"] = df["attacker_steamid"].astype(str)
        df["side"] = df["attacker_team_num"].map(SIDES)
        return df

    h = enemy(pd.read_parquet(d / "event_player_hurt.parquet"))
    # Damage capped at the health actually lost, the same as the scoreboard (no overkill).
    h["dmg"] = pd.concat([h["dmg_health"], (h["user_health"] - h["health"]).clip(lower=0)], axis=1).min(axis=1)
    k = enemy(pd.read_parquet(d / "event_player_death.parquet"))
    dmg = h.groupby(["attacker_steamid", "side"])["dmg"].sum().to_dict()
    kills = k.groupby(["attacker_steamid", "side"]).size().to_dict()
    # Opening duels: the first kill of each round. The killer wins it, the player killed loses it.
    k["round"] = k["tick"].map(rnd)
    first = k.sort_values("tick").groupby("round").head(1).copy()
    first["user_steamid"] = first["user_steamid"].astype(str)
    first["user_side"] = first["user_team_num"].map(SIDES)
    ow = first.groupby(["attacker_steamid", "side"]).size().to_dict()
    ol = first.groupby(["user_steamid", "user_side"]).size().to_dict()
    # Utility, as the report card counts it: grenade and fire damage to enemies, enemies blinded
    # (for any time at all) and teammates blinded.
    ud = h[h["weapon"].astype(str).isin(UTILITY_WEAPONS)].groupby(["attacker_steamid", "side"])["dmg"].sum().to_dict()
    bl = pd.read_parquet(d / "event_player_blind.parquet")
    bl = bl[bl["attacker_steamid"].notna()].copy()
    bl["attacker_steamid"], bl["user_steamid"] = bl["attacker_steamid"].astype(str), bl["user_steamid"].astype(str)
    bl = bl[bl["attacker_steamid"] != bl["user_steamid"]]
    bl["side"] = bl["attacker_team_num"].map(SIDES)
    same = bl["attacker_team_num"] == bl["user_team_num"]
    tf = bl[same].groupby(["attacker_steamid", "side"]).size().to_dict()
    ef = bl[~same & (bl["blind_duration"] > 0)].groupby(["attacker_steamid", "side"]).size().to_dict()
    out = {}
    for (sid, side), n in rounds.items():
        if n < MIN_SIDE_ROUNDS:
            continue
        w, lo = ow.get((sid, side), 0), ol.get((sid, side), 0)
        out[(sid, side)] = {"rounds": n, "adr": dmg.get((sid, side), 0) / n, "kpr": kills.get((sid, side), 0) / n,
                            "ow": w, "ol": lo, "onet": (w - lo) / n, "taken": (w + lo) / n,
                            "ud": int(ud.get((sid, side), 0)), "ef": ef.get((sid, side), 0), "tf": tf.get((sid, side), 0)}
        v = out[(sid, side)]
        v["udr"], v["efr"], v["tfr"] = v["ud"] / n, v["ef"] / n, v["tf"] / n
        v["tfr_less"] = -v["tfr"]   # fewer teammates blinded is better
    _STATS[m.match_id] = out
    return out


def _place(vals: list[float], x: float) -> float:
    below = sum(1 for v in vals if v < x)
    same = sum(1 for v in vals if v == x)
    return (below + same / 2) / len(vals)


# Each area: the inputs scored (higher is better), as in reportcard.LOBBY_AREAS.
AREAS = {"Firepower": ("adr", "kpr"), "Opening duels": ("onet",), "Utility": ("udr", "efr", "tfr_less")}


def _mean(rows, key):
    return sum(r[key] for r in rows) / len(rows)


def _win(rows):
    w, lo = sum(r["ow"] for r in rows), sum(r["ol"] for r in rows)
    return w / (w + lo) if w + lo else None


def role_scores(matches: list[Match], roster: list[dict], area: str = "Firepower") -> dict[str, dict]:
    """slug -> {"overall", "games", "rows": [{"side", "role", "games", "score", "adr", "kpr", "taken",
    "win", and the same with pool_ for the typical player}]}. Score is None under JUDGE_MIN games."""
    key = (",".join(m.match_id for m in matches), ",".join(p["slug"] for p in roster), area)
    if key in _FIRE:
        return _FIRE[key]
    ours = {str(s): p["slug"] for p in roster for s in p.get("steamids", [p["steamid"]])}
    every = roles.all_roles(matches)
    pool: dict[tuple, list] = defaultdict(list)
    mine: dict[str, list] = defaultdict(list)
    for m in matches:
        rl = every.get(m.match_id) or {}
        st = side_stats(m) if rl else None
        if not st:
            continue
        for (sid, side), v in st.items():
            role = ((rl.get(sid) or {}).get(side) or {}).get("role")
            if not role:
                continue
            if sid in ours:
                mine[ours[sid]].append((m.match_id, side, role, v))
            else:
                pool[(side, role)].append(v)
    inputs = AREAS[area]

    def score(side, role, v):
        p = pool[(side, role)]
        return 1 + 9 * sum(_place([x[i] for x in p], v[i]) for i in inputs) / len(inputs)

    order = [("CT", r) for r in roles.CT_ROLES] + [("T", r) for r in roles.T_ROLES]
    out = {}
    for p in roster:
        rows, every_score = [], []
        for side, role in order:
            got = [(score(side, role, v), v) for _, s, r, v in mine[p["slug"]] if (s, r) == (side, role) and pool[(s, r)]]
            if not got:
                continue
            vs, pl = [g[1] for g in got], pool[(side, role)]
            if len(pl) >= POOL_MIN:
                every_score += [g[0] for g in got]
            row = {"side": side, "role": role, "games": len(got),
                   "score": sum(g[0] for g in got) / len(got) if len(got) >= JUDGE_MIN and len(pl) >= POOL_MIN else None,
                   "pool": len(pl),
                   "win": _win(vs), "pool_win": _win(pl)}
            for k in ("adr", "kpr", "taken", "udr", "efr", "tfr"):
                row[k], row["pool_" + k] = _mean(vs, k), _mean(pl, k)
            rows.append(row)
        out[p["slug"]] = {"rows": rows, "games": len({g[0] for g in mine[p["slug"]]}),
                          "overall": sum(every_score) / len(every_score) if every_score else None}
    _FIRE[key] = out
    return out


def role_firepower(matches: list[Match], roster: list[dict]) -> dict[str, dict]:
    return role_scores(matches, roster, "Firepower")


def _typical(role: str) -> str:
    return f'Typical {role if role == "AWPer" else role.lower()}'


def _pct(v) -> str:
    return f"{v:.0%}" if v is not None else "n/a"


INTRO = {
    "Firepower": ("This compares {name} only with players doing the same job on the same side. An anchor is "
                  "scored against other anchors, so holding a quiet site does not drag the number down."),
    "Opening duels": ("An entry takes the first fight on purpose, while an anchor on a quiet site may never get "
                      "one. This scores {name}'s first fights only against players doing the same job: wins "
                      "count for, losses count against, and not taking them sits in the middle."),
    "Utility": ("A support player is there to throw the flashes and molotovs; an entry or a lurker throws fewer. "
                "This scores {name}'s grenade damage, enemies blinded and teammates blinded (fewer is better) "
                "only against players doing the same job."),
}


def _cells(area: str, r: dict) -> str:
    if area == "Firepower":
        return (f'{r["adr"]:.0f} damage, {r["kpr"]:.2f} kills a round'
                f'<small>{_typical(r["role"])}: {r["pool_adr"]:.0f} damage, {r["pool_kpr"]:.2f} kills</small>')
    if area == "Utility":
        return (f'{r["udr"]:.1f} grenade damage and {r["efr"]:.2f} enemies blinded a round, '
                f'{r["tfr"]:.2f} teammates blinded'
                f'<small>{_typical(r["role"])}: {r["pool_udr"]:.1f} damage, {r["pool_efr"]:.2f} enemies, '
                f'{r["pool_tfr"]:.2f} teammates</small>')
    mine = (f'In the first fight in {_pct(r["taken"])} of rounds, won {_pct(r["win"])}' if r["win"] is not None
            else "Never in the first fight")
    return (mine +
            f'<small>{_typical(r["role"])}: {_pct(r["pool_taken"])} of rounds, won {_pct(r["pool_win"])}</small>')


def _panel(area: str, player: dict, matches: list[Match], team_matches: list[Match], roster: list[dict]) -> str:
    fp = role_scores(team_matches, roster, area).get(player["slug"])
    if not fp or fp["overall"] is None:
        return ""
    ids = player.get("steamids", [player["steamid"]])
    today = (reportcard.career_card(matches, ids).get(area) or {}).get("score")
    name = escape(player["name"])
    trs = []
    for r in fp["rows"]:
        n = r["games"]
        guide = "<small>guide only</small>" if JUDGE_MIN <= n < GUIDE_MIN else ""
        few = "Too few games to judge" if n < JUDGE_MIN else "Too few other players in this role to compare"
        bar = (f'<span class="rf-bar"><span style="width:{r["score"] * 10:.0f}%"></span></span><b>{r["score"]:.1f}</b>'
               if r["score"] is not None else f'<span class="rf-few">{few}</span>')
        trs.append(
            f'<tr><td><b>{r["role"]} ({r["side"]})</b><small>{ROLE_TEXT[r["role"]]}</small></td>'
            f'<td>{n} game{"" if n == 1 else "s"}{guide}</td><td>{_cells(area, r)}</td><td>{bar}</td></tr>')
    today_html = f"{today:.1f}" if today is not None else "n/a"
    return (
        f'<section class="rolefire pc-{player["slug"]}"><h2>{area} by role</h2>'
        f'<p>{INTRO[area].format(name=name)} The report card score stays as it is, next to it.</p>'
        f'<div class="rf-head"><div><small>Report card, against everyone in the server</small><b>{today_html}</b></div>'
        f'<div><small>By role, against players in the same role</small><b>{fp["overall"]:.1f}</b></div></div>'
        f'<table>{"".join(trs)}</table>'
        f'<p class="rf-note">Scores run from 1 to 10, and 5.5 is a typical player in that role. Roles come from '
        f'where {name} stood 20 and 35 seconds into each round, in the {fp["games"]} games with full game data. '
        f'Fewer than {GUIDE_MIN} games in a role is a guide only.</p></section>')


def best_roles(matches: list[Match], roster: list[dict]) -> dict[str, dict]:
    """slug -> side -> {"role", "score", "games", "of", "areas": {area: score}}: of the roles he has
    played enough to be scored in all three areas, the one with the best average. Only roles he played."""
    every = {a: role_scores(matches, roster, a) for a in AREAS}
    out = {}
    for p in roster:
        sides = {}
        for side in ("CT", "T"):
            cands = []
            for r in every["Firepower"][p["slug"]]["rows"]:
                if r["side"] != side:
                    continue
                areas = {}
                for a in AREAS:
                    m = next((x for x in every[a][p["slug"]]["rows"] if (x["side"], x["role"]) == (side, r["role"])), None)
                    if m and m["score"] is not None:
                        areas[a] = m["score"]
                if len(areas) == len(AREAS):
                    cands.append({"role": r["role"], "games": r["games"], "areas": areas,
                                  "score": sum(areas.values()) / len(areas)})
            if cands:
                best = max(cands, key=lambda c: c["score"])
                best["of"] = len(cands)
                sides[side] = best
        out[p["slug"]] = sides
    return out


def _best_html(player: dict, team_matches: list[Match], roster: list[dict]) -> str:
    b = best_roles(team_matches, roster).get(player["slug"]) or {}
    if not b:
        return ""
    name = escape(player["name"])
    cards = []
    for side in ("CT", "T"):
        if side not in b:
            continue
        x = b[side]
        parts = ", ".join(f"{a} {v:.1f}" for a, v in x["areas"].items())
        alone = (" The only role on this side with enough games to judge." if x["of"] == 1
                 else f" Best of the {x['of']} roles on this side with enough games to judge.")
        cards.append(f'<div><small>{side} side</small><b>{x["role"]} {x["score"]:.1f}</b>'
                     f'<small>{parts}. From {x["games"]} games{", so a guide only" if x["games"] < GUIDE_MIN else ""}.{alone}</small></div>')
    return (f'<section class="rolefire pc-{player["slug"]}"><h2>Best role so far</h2>'
            f'<p>The role where {name} has scored best so far on each side, averaging Firepower, Opening duels '
            f'and Utility against players in that role. It only covers roles {name} has played at least '
            f'{JUDGE_MIN} times, so a role he has rarely or never tried could still suit him.</p>'
            f'<div class="rf-head">{"".join(cards)}</div></section>')


def section_html(player: dict, matches: list[Match], team_matches: list[Match], roster: list[dict]) -> str:
    """Best role so far, then Firepower, Opening duels and Utility by role: each the report card
    score beside the role-based one."""
    return _best_html(player, team_matches, roster) + "".join(_panel(a, player, matches, team_matches, roster) for a in AREAS)
