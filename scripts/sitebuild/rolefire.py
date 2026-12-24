"""Firepower by role (Treb, 24 Dec 2026).

The report card scores Firepower against all ten players in the server, whatever job they had.
Here each side of each game is scored only against players who are not us and who played the
same role on the same side (from roles.py), so an anchor is judged against other anchors.

Per side the inputs are damage a round (capped at the health the victim had, so no overkill) and
kills a round, from the saved game data. Each is placed among the same-role pool (0 to 1) and the
two are averaged onto the 1 to 10 scale, so 5.5 is a typical player in that role."""
from __future__ import annotations

import bisect
from collections import defaultdict
from html import escape

from . import reportcard, roles
from .data import Match

MIN_SIDE_ROUNDS = 5   # rounds on a side before that side counts
JUDGE_MIN = 5         # games in a role before a score is shown
GUIDE_MIN = 20        # games in a role before it is more than a guide
SIDES = {2: "T", 3: "CT"}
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
    h["dmg"] = (h["user_health"] - h["health"]).clip(lower=0)
    k = enemy(pd.read_parquet(d / "event_player_death.parquet"))
    dmg = h.groupby(["attacker_steamid", "side"])["dmg"].sum().to_dict()
    kills = k.groupby(["attacker_steamid", "side"]).size().to_dict()
    out = {(sid, side): {"rounds": n, "adr": dmg.get((sid, side), 0) / n, "kpr": kills.get((sid, side), 0) / n}
           for (sid, side), n in rounds.items() if n >= MIN_SIDE_ROUNDS}
    _STATS[m.match_id] = out
    return out


def _place(vals: list[float], x: float) -> float:
    below = sum(1 for v in vals if v < x)
    same = sum(1 for v in vals if v == x)
    return (below + same / 2) / len(vals)


def role_firepower(matches: list[Match], roster: list[dict]) -> dict[str, dict]:
    """slug -> {"overall", "games", "rows": [{"side", "role", "games", "score", "adr", "kpr",
    "pool_adr", "pool_kpr"}]}. Score is None when the role has fewer than JUDGE_MIN games."""
    key = ",".join(m.match_id for m in matches)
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

    def score(side, role, v):
        p = pool[(side, role)]
        return 1 + 9 * (_place([x["adr"] for x in p], v["adr"]) + _place([x["kpr"] for x in p], v["kpr"])) / 2

    order = [("CT", r) for r in roles.CT_ROLES] + [("T", r) for r in roles.T_ROLES]
    out = {}
    for p in roster:
        rows, every_score = [], []
        for side, role in order:
            got = [(score(side, role, v), v) for _, s, r, v in mine[p["slug"]] if (s, r) == (side, role) and pool[(s, r)]]
            if not got:
                continue
            every_score += [g[0] for g in got]
            pl = pool[(side, role)]
            rows.append({"side": side, "role": role, "games": len(got),
                         "score": sum(g[0] for g in got) / len(got) if len(got) >= JUDGE_MIN else None,
                         "adr": sum(g[1]["adr"] for g in got) / len(got), "kpr": sum(g[1]["kpr"] for g in got) / len(got),
                         "pool_adr": sum(x["adr"] for x in pl) / len(pl), "pool_kpr": sum(x["kpr"] for x in pl) / len(pl)})
        out[p["slug"]] = {"rows": rows, "games": len({g[0] for g in mine[p["slug"]]}),
                          "overall": sum(every_score) / len(every_score) if every_score else None}
    _FIRE[key] = out
    return out


def section_html(player: dict, matches: list[Match], team_matches: list[Match], roster: list[dict]) -> str:
    """The Firepower by role panel for a player page: today's score beside the role-based one."""
    fp = role_firepower(team_matches, roster).get(player["slug"])
    if not fp or fp["overall"] is None:
        return ""
    ids = player.get("steamids", [player["steamid"]])
    today = (reportcard.career_card(matches, ids).get("Firepower") or {}).get("score")
    name = escape(player["name"])
    trs = []
    for r in fp["rows"]:
        n = r["games"]
        guide = "<small>guide only</small>" if JUDGE_MIN <= n < GUIDE_MIN else ""
        bar = (f'<span class="rf-bar"><span style="width:{r["score"] * 10:.0f}%"></span></span><b>{r["score"]:.1f}</b>'
               if r["score"] is not None else '<span class="rf-few">Too few games to judge</span>')
        trs.append(
            f'<tr><td><b>{r["role"]} ({r["side"]})</b><small>{ROLE_TEXT[r["role"]]}</small></td>'
            f'<td>{n} game{"" if n == 1 else "s"}{guide}</td>'
            f'<td>{r["adr"]:.0f} damage, {r["kpr"]:.2f} kills a round'
            f'<small>Typical {r["role"] if r["role"] == "AWPer" else r["role"].lower()}: {r["pool_adr"]:.0f} damage, {r["pool_kpr"]:.2f} kills</small></td>'
            f'<td>{bar}</td></tr>')
    today_html = f"{today:.1f}" if today is not None else "n/a"
    return (
        f'<section class="rolefire pc-{player["slug"]}"><h2>Firepower by role</h2>'
        f'<p>This compares {name} only with players doing the same job on the same side. An anchor is scored '
        f'against other anchors, so holding a quiet site does not drag the number down. The report card score '
        f'stays as it is, next to it.</p>'
        f'<div class="rf-head"><div><small>Report card, against everyone in the server</small><b>{today_html}</b></div>'
        f'<div><small>By role, against players in the same role</small><b>{fp["overall"]:.1f}</b></div></div>'
        f'<table>{"".join(trs)}</table>'
        f'<p class="rf-note">Scores run from 1 to 10, and 5.5 is a typical player in that role. Roles come from '
        f'where {name} stood 20 and 35 seconds into each round, in the {fp["games"]} games with full game data. '
        f'Fewer than {GUIDE_MIN} games in a role is a guide only.</p></section>')
