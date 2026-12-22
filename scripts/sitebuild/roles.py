"""Playing style from the saved game copies (reports/gamedata): what role each player took on each
side, for every player in the server, so a typical anchor or entry can be built from real players.

Per round, from the position samples (one a second) and the kill feed:
  CT  near_site   at both 20 and 35 seconds he was within SITE_R of the same bomb site
                  (site centres are the average of every real plant on that map in our games)
  T   opening     he killed or was killed in the round's first kill
      alone       at 25 seconds he was more than LURK_R from every living T teammate
  both awp        an AWP was in his hands at 20 seconds

Per game and side the rates become a role:
  CT  AWPer if awp >= AWP_SHARE, else Anchor if near_site >= ANCHOR_SHARE, else Rotator
  T   AWPer if awp >= AWP_SHARE, else Entry if opening >= ENTRY_SHARE,
      else Lurker if alone >= LURK_SHARE, else Support
"""
from __future__ import annotations

import json
import math
from collections import Counter
from functools import lru_cache
from pathlib import Path

from .data import Match

TICK = 64
SITE_R = 900        # game units from a site centre (a player model is about 32 wide)
LURK_R = 1400
AWP_SHARE = 0.30    # minimum share of rounds for each role, on top of ranking first in his team
ANCHOR_SHARE = 0.30
ENTRY_SHARE = 0.20
LURK_GAP = 750      # average distance to his nearest living teammate at 25 seconds
MIN_ROUNDS = 6      # rounds on a side before a role is given for that game

CT_ROLES = ["Anchor", "Rotator", "AWPer"]
T_ROLES = ["Entry", "Support", "Lurker", "AWPer"]
ROLE_INFO = {
    ("CT", "Anchor"): "holds one bomb site and stays there",
    ("CT", "Rotator"): "plays mid or between sites and moves to help",
    ("CT", "AWPer"): "plays with the AWP",
    ("T", "Entry"): "first into the fight: takes the opening duel",
    ("T", "Support"): "plays with the pack behind the entry, with utility and trades",
    ("T", "Lurker"): "plays away from the team, on his own",
    ("T", "AWPer"): "plays with the AWP",
}


def _gamedata(m: Match) -> Path | None:
    p = m.stats_path.parent / "gamedata" / m.stats_path.name.replace("_stats.json", "")
    return p if (p / "ticks.parquet").exists() else None


def _sites(matches: list[Match]) -> dict[str, dict[int, tuple[float, float, float]]]:
    """map -> {site id: (x, y, z) average plant spot}."""
    import pandas as pd
    acc: dict[str, dict[int, list]] = {}
    for m in matches:
        gd = _gamedata(m)
        if not gd or not (gd / "event_bomb_planted.parquet").exists():
            continue
        b = pd.read_parquet(gd / "event_bomb_planted.parquet")
        for _, r in b.iterrows():
            if any(isinstance(r[c], float) and math.isnan(r[c]) for c in ("user_X", "user_Y", "user_Z")):
                continue
            acc.setdefault(m.map, {}).setdefault(int(r["site"]), []).append((r["user_X"], r["user_Y"], r["user_Z"]))
    return {mp: {s: tuple(sum(v[i] for v in pts) / len(pts) for i in range(3)) for s, pts in sites.items()}
            for mp, sites in acc.items()}


def game_roles(m: Match, sites: dict) -> dict[str, dict[str, dict]]:
    """sid -> side -> {"rounds", "near_site", "opening", "alone", "awp" (shares), "role"}."""
    import pandas as pd
    gd = _gamedata(m)
    site = sites.get(m.map) or {}
    if not gd or len(site) < 2:
        return {}
    meta = json.loads((gd / "meta.json").read_text(encoding="utf-8"))
    tk = pd.read_parquet(gd / "ticks.parquet", columns=["tick", "steamid", "team_num", "is_alive", "X", "Y", "Z",
                                                        "active_weapon_name"])
    tk = tk.dropna(subset=["X", "Y", "Z", "team_num"])
    tk["steamid"] = tk["steamid"].astype(str)
    ticks = sorted(tk["tick"].unique())
    by_tick = {t: g for t, g in tk.groupby("tick")}
    deaths = pd.read_parquet(gd / "event_player_death.parquet",
                             columns=["tick", "attacker_steamid", "user_steamid"])

    def at(t):
        # first sample at or after t
        import bisect
        i = bisect.bisect_left(ticks, t)
        return by_tick.get(ticks[i]) if i < len(ticks) else None

    def near(row):
        return min(range(len(site)), key=lambda k: _d3(row, list(site.values())[k])) \
            if min(_d3(row, s) for s in site.values()) <= SITE_R else None

    acc: dict[str, dict[str, Counter]] = {}
    for rd in meta["rounds"]:
        s20, s25, s35 = at(rd["start"] + 20 * TICK), at(rd["start"] + 25 * TICK), at(rd["start"] + 35 * TICK)
        if s20 is None or s20["tick"].iloc[0] >= rd["end"]:
            continue
        rd_deaths = deaths[(deaths["tick"] >= rd["start"]) & (deaths["tick"] <= rd["end"])].sort_values("tick")
        first = rd_deaths.iloc[0] if len(rd_deaths) else None
        opening = {str(first["attacker_steamid"]), str(first["user_steamid"])} if first is not None else set()
        alive20 = s20[s20["is_alive"] == True]  # noqa: E712
        for _, p in alive20.iterrows():
            sid, side = p["steamid"], "T" if int(p["team_num"]) == 2 else "CT"
            c = acc.setdefault(sid, {}).setdefault(side, Counter())
            c["rounds"] += 1
            c["opening"] += sid in opening
            c["awp"] += "AWP" in str(p["active_weapon_name"] or "").upper()
            if side == "CT":
                later = s35[(s35["steamid"] == sid) & (s35["is_alive"] == True)] if s35 is not None else None  # noqa: E712
                a = near(p)
                c["near_site"] += a is not None and later is not None and len(later) and near(later.iloc[0]) == a
            else:
                frame = s25 if s25 is not None else s20
                me = frame[(frame["steamid"] == sid) & (frame["is_alive"] == True)]  # noqa: E712
                mates = frame[(frame["team_num"] == 2) & (frame["is_alive"] == True) & (frame["steamid"] != sid)]  # noqa: E712
                if len(me) and len(mates):
                    gap = min(_d3(me.iloc[0], r) for _, r in mates.iterrows())
                    c["alone"] += gap > LURK_R
                    c["gap"] += gap
                    c["gap_n"] += 1
    out = {}
    for sid, sides in acc.items():
        for side, c in sides.items():
            n = c["rounds"]
            if n < MIN_ROUNDS:
                continue
            sh = {k: c[k] / n for k in ("near_site", "opening", "alone", "awp")}
            sh["gap"] = c["gap"] / c["gap_n"] if c["gap_n"] else 0.0
            out.setdefault(sid, {})[side] = dict(sh, rounds=n)
    sb = m.summary["scoreboard"]
    for team in (sb["my_team"], sb["opponents"]):
        ids = [p["steamid"] for p in team]
        for side in ("CT", "T"):
            rows = {s: out[s][side] for s in ids if side in out.get(s, {})}
            _assign(rows, side)
    return out


def _assign(rows: dict[str, dict], side: str) -> None:
    """Roles within one team on one side, as a pro team splits them: one AWPer, then on CT the two
    players who stay on a site most are the anchors; on T the player in most opening duels is the
    entry and the one furthest from his teammates the lurker. Each needs to clear a minimum."""
    left = dict(rows)

    def take(key, minimum, role, k=1):
        for s in sorted(left, key=lambda s: -left[s][key])[:k]:
            if left[s][key] >= minimum:
                rows[s]["role"] = role
                del left[s]

    take("awp", AWP_SHARE, "AWPer")
    if side == "CT":
        take("near_site", ANCHOR_SHARE, "Anchor", k=2)
        for s in left:
            rows[s]["role"] = "Rotator"
    else:
        take("opening", ENTRY_SHARE, "Entry")
        take("gap", LURK_GAP, "Lurker")
        for s in left:
            rows[s]["role"] = "Support"


def _d3(a, b) -> float:
    ax, ay, az = (a["X"], a["Y"], a["Z"]) if not isinstance(a, tuple) else a
    bx, by, bz = (b["X"], b["Y"], b["Z"]) if not isinstance(b, tuple) else b
    return math.sqrt((ax - bx) ** 2 + (ay - by) ** 2 + (az - bz) ** 2)


_CACHE: dict[str, dict] = {}


def all_roles(matches: list[Match]) -> dict[str, dict]:
    """match_id -> game_roles, worked out once per build."""
    key = ",".join(m.match_id for m in matches)
    if key not in _CACHE:
        sites = _sites(matches)
        _CACHE[key] = {m.match_id: game_roles(m, sites) for m in matches}
    return _CACHE[key]
