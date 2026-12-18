#!/usr/bin/env python3
"""
parse_demo.py -- turn a raw CS2 demo into structured stats for TREB (team MOD).

This script does the deterministic number-crunching. It does NOT write coaching
prose -- that's Claude's job (see CLAUDE.md), reading the JSON this produces.
Keeping the two separate means the numbers are always real demo data, never
something an LLM guessed at.

Usage:
    python scripts/parse_demo.py some_match.dem --player TREB --team MOD
    python scripts/parse_demo.py some_match.dem.bz2 --player TREB --team MOD

A .dem.bz2 is decompressed to a temporary file first; the temp copy is deleted
when parsing finishes (success or failure).

Output:
    reports/<timestamp>_<map>_stats.json   (machine-readable, what Claude reads)
    reports/<timestamp>_<map>_stats.md     (human-readable scoreboard + round table)

Verified against real Valve matchmaking demos (demoparser2 0.42, Dec 2026).
How the numbers are defined:
  - Rounds: each round_end with a T/CT winner. The "live" part of a round runs
    from round_freeze_end to round_end. Kills after round_end (exit frags)
    count towards K/D for that round but not towards openings, trades, clutches.
  - Teams: read per round from the player state at freeze-end, so side swaps
    and disconnects are handled. Teamkills and suicides are never counted as kills.
  - Damage/ADR: health damage only, capped at the victim's remaining health
    (so a 114-damage headshot on a 30hp player counts as 30), team damage excluded.
  - Trade kill: TREB kills enemy E within TRADE_WINDOW_SECONDS of E killing
    one of TREB's teammates. Traded death: TREB is killed by E and a teammate
    kills E within the window.
  - KAST: rounds where TREB got a Kill, Assist, Survived, or was Traded.
  - Clutch: TREB is the last one alive on his team while enemies are still alive.
  - Tick rate is measured from the demo's game clock, not assumed.
"""

import argparse
import bz2
import json
import shutil
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

try:
    from demoparser2 import DemoParser
except ImportError:
    print("ERROR: demoparser2 isn't installed. Run: pip install -r requirements.txt", file=sys.stderr)
    sys.exit(1)

import pandas as pd

TRADE_WINDOW_SECONDS = 5.0
FALLBACK_TICKRATE = 64
SETUP_SECONDS = 20  # where a player is this long after freeze end = their setup spot
SIDE_NAME = {2: "T", 3: "CT"}
SIDE_NUM = {"T": 2, "CT": 3}
UTILITY_DAMAGE_WEAPONS = {"hegrenade", "inferno", "molotov", "incgrenade"}
GRENADE_THROWS = {
    "weapon_flashbang": "flashes",
    "weapon_smokegrenade": "smokes",
    "weapon_hegrenade": "he",
    "weapon_molotov": "molotovs",
    "weapon_incgrenade": "molotovs",
    "weapon_decoy": "decoys",
}
# Team-average equipment value at freeze end -> rough buy label.
BUY_THRESHOLDS = [(1500, "eco"), (3500, "force/half"), (10**9, "full")]


# ---------------- Aim ----------------
# Weapons that don't count as aimed shots.
NON_AIM_WEAPONS = {"knife", "knife_t", "bayonet", "taser", "c4", "hegrenade", "flashbang",
                   "smokegrenade", "molotov", "incgrenade", "decoy", "inferno", "world"}
FIRST_SHOT_GAP_SECONDS = 1.0   # a shot after this long without firing starts a new engagement
HIT_WINDOW_TICKS = 2           # a hit within this many ticks of a shot counts as that shot's
MOVING_SPEED = 75.0            # units per second; above this, shots spread (about a third of
                               # running speed with a rifle)


def weapon_name(w) -> str:
    s = str(w or "").lower()
    return s[7:] if s.startswith("weapon_") else s


def is_aim_weapon(w) -> bool:
    n = weapon_name(w)
    return bool(n) and n not in NON_AIM_WEAPONS and not n.startswith("knife")


def is_head(hitgroup) -> bool:
    return str(hitgroup).strip().lower() in ("head", "1", "1.0", "hitgroup_head")


def aim_stats(shots, hits, tickrate):
    """Per-player aim numbers from gun shots and the enemy hits they caused.

    shots: [{"sid", "tick", "speed" (or None)}], gun shots in live rounds.
    hits:  [{"sid", "tick", "head"}], gun damage to enemies in live rounds.
    Several hurt events on the same tick (shotgun pellets, one bullet through two
    players) count as one hit. A shot is the first of an engagement when the player
    hadn't fired for FIRST_SHOT_GAP_SECONDS; it hit if a hit landed within
    HIT_WINDOW_TICKS."""
    gap = FIRST_SHOT_GAP_SECONDS * tickrate
    by_sid = defaultdict(list)
    for s in shots:
        by_sid[s["sid"]].append(s)
    hit_ticks = defaultdict(set)
    head_ticks = defaultdict(set)
    for h in hits:
        hit_ticks[h["sid"]].add(int(h["tick"]))
        if h["head"]:
            head_ticks[h["sid"]].add(int(h["tick"]))
    out = {}
    for sid in set(by_sid) | set(hit_ticks):
        ss = sorted(by_sid.get(sid, []), key=lambda s: s["tick"])
        hts = sorted(hit_ticks.get(sid, set()))
        first = first_hit = 0
        prev = None
        for s in ss:
            if prev is None or s["tick"] - prev > gap:
                first += 1
                if any(s["tick"] <= h <= s["tick"] + HIT_WINDOW_TICKS for h in hts):
                    first_hit += 1
            prev = s["tick"]
        speeds = [s["speed"] for s in ss if s.get("speed") is not None]
        out[sid] = {
            "shots": len(ss), "hits": len(hts), "head_hits": len(head_ticks.get(sid, set())),
            "first_shots": first, "first_shot_hits": first_hit,
            "shots_with_speed": len(speeds),
            "moving_shots": sum(1 for v in speeds if v > MOVING_SPEED),
        }
    return out


def aim_summary(a):
    """Percentages for the stats file (None where there's nothing to divide by)."""
    if not a:
        return None
    pct = lambda x, n: round(100 * x / n, 1) if n else None
    return dict(a,
                accuracy_pct=pct(a["hits"], a["shots"]),
                head_hit_pct=pct(a["head_hits"], a["hits"]),
                first_shot_pct=pct(a["first_shot_hits"], a["first_shots"]),
                moving_shot_pct=pct(a["moving_shots"], a["shots_with_speed"]))


# ---------------- Game data (compact copy of each game) ----------------
# Saved next to the stats so new stats can be worked out for old games without the
# demo. Events keep every column the parser gives, plus where the players involved were.
GAMEDATA_EVENTS = [
    "round_start", "round_freeze_end", "round_end", "round_officially_ended",
    "player_death", "player_hurt", "weapon_fire", "player_blind",
    "bomb_beginplant", "bomb_planted", "bomb_begindefuse", "bomb_defused", "bomb_exploded",
    "hegrenade_detonate", "flashbang_detonate", "smokegrenade_detonate", "inferno_startburn",
    "decoy_started", "item_purchase", "player_spawn", "player_disconnect", "rank_update",
]
EVENT_PLAYER_PROPS = ["X", "Y", "Z", "pitch", "yaw", "last_place_name", "team_num", "health"]
# No velocity fields: the parser works them out between requested ticks, which is
# meaningless for scattered ticks. Speed comes from positions (shot ticks and the tick
# before each are saved for that).
GAMEDATA_TICK_PROPS = [
    "X", "Y", "Z", "pitch", "yaw",
    "last_place_name", "is_alive", "health", "armor_value", "has_helmet", "has_defuser",
    "team_num", "active_weapon_name", "balance", "current_equip_value",
]


def _arrow_safe(df):
    """Object columns can hold mixed types, which parquet can't store: make them text."""
    df = df.copy()
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].map(lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))
    return df


def collect_game_data(parser, rounds, tickrate, W):
    """Tables for the compact copy: every listed event, player state once a second in
    live rounds and at every kill and shot, and grenade paths."""
    tables = {}
    for name in GAMEDATA_EVENTS:
        try:
            df = parser.parse_event(name, player=EVENT_PLAYER_PROPS)
        except Exception:
            try:
                df = parser.parse_event(name)
            except Exception:
                continue
        if isinstance(df, pd.DataFrame) and not df.empty:
            tables[f"event_{name}"] = df
    sample = set()
    for rd in rounds:
        sample.update(range(int(rd["start"]), int(rd["end"]) + 1, int(tickrate)))
    for name in ("event_player_death", "event_weapon_fire", "event_player_hurt"):
        if name in tables and "tick" in tables[name].columns:
            ticks_ = [int(x) for x in tables[name]["tick"].dropna()]
            sample.update(ticks_)
            if name == "event_weapon_fire":
                sample.update(x - 1 for x in ticks_)   # for speed at each shot
    try:
        tables["ticks"] = parser.parse_ticks(GAMEDATA_TICK_PROPS, ticks=sorted(sample))
    except Exception as e:
        log_warn(W, f"game data: couldn't read player state ({e}); trying fewer fields.")
        try:
            tables["ticks"] = parser.parse_ticks(["X", "Y", "Z", "last_place_name", "is_alive",
                                                  "health", "team_num"], ticks=sorted(sample))
        except Exception as e2:
            log_warn(W, f"game data: player state not saved ({e2}).")
    try:
        g = parser.parse_grenades()
        if isinstance(g, pd.DataFrame) and not g.empty:
            tables["grenades"] = g
    except Exception as e:
        log_warn(W, f"game data: grenade paths not saved ({e}).")
    meta = {"tickrate": tickrate, "rounds": [{k: rd.get(k) for k in ("n", "start", "end", "winner_side", "reason")}
                                             for rd in rounds],
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "tables": sorted(tables)}
    return {"meta": meta, "tables": tables}


def write_game_data(folder: Path, gamedata) -> int:
    """Write the tables as parquet files plus meta.json. Returns total bytes written."""
    folder.mkdir(parents=True, exist_ok=True)
    total = 0
    for name, df in gamedata["tables"].items():
        path = folder / f"{name}.parquet"
        _arrow_safe(df).to_parquet(path, compression="zstd", index=False)
        total += path.stat().st_size
    meta_path = folder / "meta.json"
    meta_path.write_text(json.dumps(gamedata["meta"], indent=2, default=str), encoding="utf-8")
    return total + meta_path.stat().st_size


def load_game_data(folder: Path) -> dict:
    """Read a saved game back: {"meta": {...}, "<table>": DataFrame, ...}."""
    folder = Path(folder)
    out = {"meta": json.loads((folder / "meta.json").read_text(encoding="utf-8"))}
    for f in folder.glob("*.parquet"):
        out[f.stem] = pd.read_parquet(f)
    return out


def log_warn(warnings_list, msg):
    print(f"WARNING: {msg}", file=sys.stderr)
    warnings_list.append(msg)


def safe_event(parser, name, warnings_list, **kwargs):
    try:
        df = parser.parse_event(name, **kwargs)
        return df if isinstance(df, pd.DataFrame) else pd.DataFrame()
    except Exception as e:
        log_warn(warnings_list, f"could not parse event '{name}': {e}")
        return pd.DataFrame()


def to_sid(v):
    """Normalise a steamid to a string ('' for missing/world)."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    s = str(v)
    if s.endswith(".0"):
        s = s[:-2]
    return "" if s in ("0", "nan", "None") else s


def buy_label(avg_value, rnd, half_len):
    if rnd == 1 or rnd == half_len + 1:
        return "pistol"
    for limit, label in BUY_THRESHOLDS:
        if avg_value < limit:
            return label
    return "full"


def decompress_if_needed(demo_path: Path):
    if demo_path.suffix not in (".bz2", ".zst"):
        return demo_path, demo_path.name, lambda: None
    display_name = demo_path.stem
    print(f"Decompressing {demo_path.name} ...")
    tmp_dir = Path(tempfile.mkdtemp(prefix="cs2demo_"))
    tmp_dem_path = tmp_dir / display_name
    if demo_path.suffix == ".zst":  # FACEIT demos come as .dem.zst
        from compression import zstd
        opener = zstd.open
    else:
        opener = bz2.open
    with opener(demo_path, "rb") as src, open(tmp_dem_path, "wb") as dst:
        shutil.copyfileobj(src, dst)
    return tmp_dem_path, display_name, lambda: shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description="Parse a CS2 demo (.dem, .dem.bz2 or .dem.zst) into TREB-focused stats.")
    ap.add_argument("demo_path")
    ap.add_argument("--player", default="TREB", help="In-game name to focus on (case-insensitive)")
    ap.add_argument("--steamid", default=None, help="SteamID64 of the player (overrides name matching)")
    ap.add_argument("--team", default="MOD", help="Team name, for labelling only (matchmaking demos carry no clan tag)")
    ap.add_argument("--out", default="reports")
    ap.add_argument("--played-on", default=None,
                    help="Date the game was played, YYYY-MM-DD (e.g. from a teammate's file name)")
    ap.add_argument("--backfill", action="store_true",
                    help="Re-parse a game that's already been reviewed: overwrite its existing stats "
                         "files (same name, so the review stays paired), after checking the main "
                         "numbers match. The old stats file is kept as <name>_stats.json.bak.")
    args = ap.parse_args()

    orig = Path(args.demo_path)
    if not orig.exists():
        print(f"ERROR: {orig} does not exist.", file=sys.stderr)
        sys.exit(1)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    warnings_list = []
    demo_path, display_name, cleanup = decompress_if_needed(orig)
    try:
        payload = analyse(demo_path, display_name, args, warnings_list)
    finally:
        cleanup()
    # The demo holds no date, so keep the file's own saved time: the nearest thing to when
    # the game was played (CS2 writes the demo when the match is downloaded).
    if payload.get("summary") is not None:
        payload["summary"]["demo_saved_at"] = datetime.fromtimestamp(orig.stat().st_mtime, timezone.utc).isoformat()
        # FACEIT servers name themselves; everything else is Valve matchmaking (Premier).
        server = str(payload["summary"].get("server") or "")
        payload["summary"]["platform"] = "FACEIT" if "faceit" in server.lower() else "Premier"
        if args.played_on:
            payload["summary"]["played_on"] = args.played_on
    if args.backfill:
        base = backfill_base(out_dir, payload)
        if base is None:
            sys.exit(1)
        write_outputs(out_dir, payload, base=base)
    else:
        write_outputs(out_dir, payload)


# Numbers that must match the existing stats file before a backfill overwrites it.
BACKFILL_CHECK = ("kills", "deaths", "assists", "total_damage", "rounds_played")


def backfill_base(out_dir: Path, payload):
    """The existing stats file's base path for this match, after checking the new parse
    agrees with it (same score, same main numbers for every player). None = don't write."""
    s = payload.get("summary")
    if not s:
        print("ERROR: the parse failed, nothing to backfill.", file=sys.stderr)
        return None
    mid = s["demo_file"][:21]
    found = []
    for f in sorted(out_dir.glob("*_stats.json")):
        old = json.loads(f.read_text(encoding="utf-8")).get("summary") or {}
        if str(old.get("demo_file", ""))[:21] == mid:
            found.append((f, old))
    if len(found) != 1:
        print(f"ERROR: expected one existing stats file for match {mid}, found {len(found)}. "
              "Use the normal (non-backfill) run for a new game.", file=sys.stderr)
        return None
    f, old = found[0]
    problems = []
    if old.get("score") != s.get("score"):
        problems.append(f"score {old.get('score')} vs {s.get('score')}")
    def rows(summ):
        sb = summ.get("scoreboard") or {}
        return {p["steamid"]: p for side in ("my_team", "opponents") for p in sb.get(side, [])}
    o, n = rows(old), rows(s)
    if set(o) != set(n):
        problems.append("different players")
    for sid in set(o) & set(n):
        for k in BACKFILL_CHECK:
            if o[sid].get(k) != n[sid].get(k):
                problems.append(f"{o[sid].get('name')}: {k} {o[sid].get(k)} vs {n[sid].get(k)}")
    if problems:
        print("ERROR: the new parse doesn't match the existing stats, so nothing was overwritten:\n  "
              + "\n  ".join(problems[:20]), file=sys.stderr)
        return None
    bak = f.with_name(f.name + ".bak")
    if not bak.exists():   # keep the original, not an earlier backfill
        shutil.copyfile(f, bak)
    print(f"Backfill: main numbers match {f.name}; original kept as {bak.name}")
    return f.with_name(f.name[: -len("_stats.json")])


def analyse(demo_path, display_name, args, W):
    print(f"Parsing {display_name} ...")
    parser = DemoParser(str(demo_path))

    try:
        header = parser.parse_header()
    except Exception as e:
        log_warn(W, f"could not parse header: {e}")
        header = {}
    map_name = header.get("map_name", "unknown_map")

    # ---------------- Identity ----------------
    pinfo = parser.parse_player_info()
    pinfo["sid"] = pinfo["steamid"].map(to_sid)
    names = dict(zip(pinfo["sid"], pinfo["name"]))
    if args.steamid:
        target = to_sid(args.steamid)
        if target not in names:
            log_warn(W, f"steamid {target} not found in this demo. Players: {sorted(names.values())}")
    else:
        m = pinfo[pinfo["name"].str.strip().str.lower() == args.player.lower()]
        if len(m) == 0:
            # looser: name contains the player tag
            m = pinfo[pinfo["name"].str.lower().str.contains(args.player.lower(), regex=False)]
        if len(m) == 0:
            log_warn(W, f"no player named '{args.player}' found. Players: {sorted(names.values())}")
            return {"header": header, "summary": None, "warnings": W, "source_demo": display_name}
        if len(m) > 1:
            log_warn(W, f"several players match '{args.player}': {m['name'].tolist()} -- using the first. "
                        f"Re-run with --steamid to pick the right one.")
        target = m.iloc[0]["sid"]
    target_name = names.get(target)

    # Known MOD roster (team.json in the project root), used to flag stand-ins.
    roster_sids = set()
    roster_file = Path(__file__).resolve().parent.parent / "team.json"
    if roster_file.exists():
        try:
            roster_sids = {to_sid(s) for m in json.loads(roster_file.read_text(encoding="utf-8"))["players"]
                           for s in [m["steamid"], *m.get("alt_steamids", [])]}
        except Exception as e:
            log_warn(W, f"couldn't read team.json: {e}")
    print(f"Target player: {target_name} ({target})")

    # ---------------- Tick rate ----------------
    tickrate = FALLBACK_TICKRATE
    try:
        gt = parser.parse_ticks(["game_time"], ticks=[2000, 8400])
        gt = gt.drop_duplicates("tick").sort_values("tick")
        if len(gt) == 2:
            dt = gt["game_time"].iloc[1] - gt["game_time"].iloc[0]
            if dt > 0:
                tickrate = round(6400 / dt)
    except Exception as e:
        log_warn(W, f"couldn't measure tick rate ({e}); assuming {FALLBACK_TICKRATE}.")
    trade_ticks = TRADE_WINDOW_SECONDS * tickrate

    # ---------------- Rounds ----------------
    rend = safe_event(parser, "round_end", W)
    rend = rend[rend["winner"].isin(["T", "CT"])].sort_values("tick").reset_index(drop=True)
    freeze = safe_event(parser, "round_freeze_end", W)
    freeze_ticks = sorted(freeze["tick"].tolist()) if not freeze.empty else []
    if rend.empty:
        log_warn(W, "no completed rounds found -- can't build stats.")
        return {"header": header, "summary": None, "warnings": W, "source_demo": display_name}

    # FACEIT demos can hold a pre-match round before the match goes live. The game marks
    # the real start with begin_new_match: rounds that ended before it don't count.
    live_from = 0
    bnm = safe_event(parser, "begin_new_match", W)
    if not bnm.empty and "tick" in bnm:
        live_from = int(bnm["tick"].max())
        dropped = int((rend["tick"] < live_from).sum())
        if dropped:
            log_warn(W, f"ignored {dropped} round(s) played before the match went live (pre-match rounds).")
            rend = rend[rend["tick"] >= live_from].reset_index(drop=True)
    if rend.empty:
        log_warn(W, "no completed rounds found after the match went live -- can't build stats.")
        return {"header": header, "summary": None, "warnings": W, "source_demo": display_name}

    rounds = []
    prev_end = live_from
    for i, r in rend.iterrows():
        end = int(r["tick"])
        fz = [t for t in freeze_ticks if prev_end < t < end]
        start = fz[-1] if fz else prev_end
        if not fz:
            log_warn(W, f"round {i+1}: no freeze-end tick found; using previous round end as start.")
        # A round that never left freeze time (a surrender vote) has no freeze-end tick. Read
        # the sides at its end instead of the last round's end, so a half-time swap counts.
        rounds.append({"n": i + 1, "start": start, "end": end, "prev_end": prev_end,
                       "state_tick": start if fz else end,
                       "winner_side": r["winner"], "reason": r.get("reason")})
        prev_end = end
    n_rounds = len(rounds)

    def round_of(tick):
        """(round number, is_live) for a tick; post-round ticks belong to the round just ended."""
        for rd in rounds:
            if tick <= rd["end"]:
                if tick >= rd["start"]:
                    return rd["n"], True
                # between previous round end and this freeze end
                return (rd["n"] - 1 if rd["n"] > 1 else None), False
        return rounds[-1]["n"], False

    # Per-round player state at freeze end.
    state = parser.parse_ticks(["team_num", "is_alive", "current_equip_value", "balance"],
                               ticks=[rd["state_tick"] for rd in rounds])
    state["sid"] = state["steamid"].map(to_sid)
    tick_to_round = {rd["state_tick"]: rd["n"] for rd in rounds}
    team_of = {}      # (round, sid) -> team_num
    roster = {}       # round -> {team_num: [sids alive at freeze end]}
    equip = {}        # (round, sid) -> value
    for _, row in state.iterrows():
        rn = tick_to_round.get(int(row["tick"]))
        if rn is None:
            continue
        tn = int(row["team_num"]) if not pd.isna(row["team_num"]) else 0
        team_of[(rn, row["sid"])] = tn
        ev = row["current_equip_value"]
        equip[(rn, row["sid"])] = 0 if pd.isna(ev) else int(ev)
        if tn in (2, 3) and row["is_alive"] == True:  # NaN-safe
            roster.setdefault(rn, {2: [], 3: []})[tn].append(row["sid"])

    def team(rn, sid):
        return team_of.get((rn, sid))

    for rd in rounds:
        rn = rd["n"]
        rd["my_team"] = team(rn, target)
        rd["side"] = SIDE_NAME.get(rd["my_team"])
        rd["won"] = (rd["my_team"] == SIDE_NUM[rd["winner_side"]]) if rd["my_team"] else None
        if rd["my_team"] is None:
            log_warn(W, f"round {rn}: {target_name} not found in the player state at round start.")

    # Score and halves.
    my_score = sum(1 for rd in rounds if rd["won"])
    opp_score = sum(1 for rd in rounds if rd["won"] is False)
    half_len = 12
    try:
        cv = parser.parse_event("server_cvar")
        mr = cv[cv["name"] == "mp_maxrounds"]
        if not mr.empty:
            half_len = int(mr["value"].iloc[-1]) // 2
    except Exception:
        pass

    # Final teammates (whole match), from the last round they appear in.
    all_sids = set(pinfo["sid"])
    def teammate_in_round(rn, sid):
        return sid != target and team(rn, sid) is not None and team(rn, sid) == team(rn, target)

    # ---------------- Kills ----------------
    kills = safe_event(parser, "player_death", W, other=["is_warmup_period"])
    if "is_warmup_period" in kills.columns:
        kills = kills[~kills["is_warmup_period"].fillna(False).astype(bool)]
    kills = kills.sort_values("tick").reset_index(drop=True)
    for c in ("attacker_steamid", "user_steamid", "assister_steamid"):
        kills["_" + c] = kills[c].map(to_sid) if c in kills.columns else ""
    rl = kills["tick"].map(round_of)
    kills["_round"] = [x[0] for x in rl]
    kills["_live"] = [x[1] for x in rl]
    kills = kills[kills["_round"].notna()]
    # End-of-match artifacts: 'world' deaths after the final round has ended.
    artifacts = (kills["tick"] > rounds[-1]["end"]) & (kills["weapon"] == "world")
    if artifacts.any():
        kills = kills[~artifacts]

    def kill_type(row):
        a, v, rn = row["_attacker_steamid"], row["_user_steamid"], row["_round"]
        if not a or a == v:
            return "suicide/world"
        ta, tv = team(rn, a), team(rn, v)
        if ta is not None and ta == tv:
            return "teamkill"
        return "enemy"
    kills["_type"] = kills.apply(kill_type, axis=1)

    # ---------------- Damage (capped) ----------------
    hurt = safe_event(parser, "player_hurt", W).sort_values("tick")
    hurt["a_sid"] = hurt["attacker_steamid"].map(to_sid)
    hurt["v_sid"] = hurt["user_steamid"].map(to_sid)
    hp = {}
    cur_round_hp = None
    dmg_by = defaultdict(int)          # (round, attacker) -> capped enemy damage
    util_dmg_by = defaultdict(int)     # attacker -> utility damage
    for row in hurt.itertuples(index=False):
        rn, _live = round_of(row.tick)
        if rn is None:
            continue
        if rn != cur_round_hp:
            hp, cur_round_hp = {}, rn
        before = hp.get(row.v_sid, 100)
        capped = max(0, min(int(row.dmg_health), before))
        hp[row.v_sid] = int(row.health)
        a, v = row.a_sid, row.v_sid
        if a and a != v and team(rn, a) is not None and team(rn, a) != team(rn, v):
            dmg_by[(rn, a)] += capped
            if str(row.weapon) in UTILITY_DAMAGE_WEAPONS:
                util_dmg_by[a] += capped

    # ---------------- Utility ----------------
    fire = safe_event(parser, "weapon_fire", W)
    fire["u_sid"] = fire["user_steamid"].map(to_sid) if not fire.empty else ""
    thrown = defaultdict(lambda: defaultdict(int))
    for row in fire[fire["weapon"].isin(GRENADE_THROWS.keys())].itertuples(index=False):
        thrown[row.u_sid][GRENADE_THROWS[row.weapon]] += 1

    # Aim: gun shots and the enemy hits they caused, in live rounds only.
    shots, hits_list = [], []
    if not fire.empty:
        gun = fire[fire["weapon"].map(is_aim_weapon)]
        for row in gun.itertuples(index=False):
            rn, live = round_of(row.tick)
            if rn is not None and live:
                shots.append({"sid": row.u_sid, "tick": int(row.tick), "speed": None})
    if not hurt.empty and "weapon" in hurt.columns:
        hg = "hitgroup" if "hitgroup" in hurt.columns else None
        if hg is None:
            log_warn(W, "player_hurt has no hitgroup column: head-hit rate unavailable.")
        for row in hurt.itertuples(index=False):
            rn, live = round_of(row.tick)
            a, v = row.a_sid, row.v_sid
            if (rn is None or not live or not a or a == v or not is_aim_weapon(row.weapon)
                    or team(rn, a) is None or team(rn, a) == team(rn, v)):
                continue
            hits_list.append({"sid": a, "tick": int(row.tick),
                              "head": is_head(getattr(row, hg)) if hg else False})
    if shots:
        # Speed from the player's own movement between the tick before the shot and the
        # shot tick. (The parser's velocity fields are worked out between whichever ticks
        # are requested, so they're meaningless for scattered ticks.)
        try:
            want = sorted({s["tick"] for s in shots} | {s["tick"] - 1 for s in shots})
            pos = parser.parse_ticks(["X", "Y"], ticks=want)
            xy = {(int(r.tick), to_sid(r.steamid)): (r.X, r.Y) for r in pos.itertuples(index=False)
                  if not pd.isna(r.X) and not pd.isna(r.Y)}
            for s in shots:
                a, b = xy.get((s["tick"] - 1, s["sid"])), xy.get((s["tick"], s["sid"]))
                if a and b:
                    s["speed"] = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 * tickrate
        except Exception as e:
            log_warn(W, f"couldn't read player positions at shots ({e}): shots on the move unavailable.")
    aim_by = aim_stats(shots, hits_list, tickrate)

    blind = safe_event(parser, "player_blind", W)
    flash_stats = defaultdict(lambda: {"enemies_flashed": 0, "enemy_blind_seconds": 0.0, "teammates_flashed": 0})
    for row in blind.itertuples(index=False):
        a, v = to_sid(row.attacker_steamid), to_sid(row.user_steamid)
        rn, _ = round_of(row.tick)
        if not a or a == v or rn is None:
            continue
        if team(rn, a) == team(rn, v):
            flash_stats[a]["teammates_flashed"] += 1
        elif row.blind_duration and row.blind_duration > 0:
            flash_stats[a]["enemies_flashed"] += 1
            flash_stats[a]["enemy_blind_seconds"] += float(row.blind_duration)

    plants = safe_event(parser, "bomb_planted", W)
    defuses = safe_event(parser, "bomb_defused", W)
    plant_rounds = defaultdict(list)
    for row in plants.itertuples(index=False):
        plant_rounds[to_sid(row.user_steamid)].append(round_of(row.tick)[0])
    defuse_rounds = defaultdict(list)
    for row in defuses.itertuples(index=False):
        defuse_rounds[to_sid(row.user_steamid)].append(round_of(row.tick)[0])

    # ---------------- Places (the game's own callout names, e.g. "BombsiteB") ----------------
    # Where each player was SETUP_SECONDS into the round, and where everyone was at each
    # kill and bomb plant. Added 2026-12-16; older stats files don't have these fields.
    setup_tick = {rd["n"]: rd["start"] + SETUP_SECONDS * tickrate for rd in rounds
                  if rd["start"] + SETUP_SECONDS * tickrate < rd["end"]}
    place_at = {}   # (tick, sid) -> (place name or None, alive)
    try:
        wanted = set(setup_tick.values()) | {int(x) for x in kills["tick"]} | \
                 ({int(x) for x in plants["tick"]} if not plants.empty else set())
        pl = parser.parse_ticks(["last_place_name", "is_alive"], ticks=sorted(wanted))
        for row in pl.to_dict("records"):
            name = row.get("last_place_name")
            name = name if isinstance(name, str) and name else None
            alive = row.get("is_alive")
            place_at[(int(row["tick"]), to_sid(row["steamid"]))] = (name, alive is True)
    except Exception as e:
        log_warn(W, f"couldn't read player places ({e}); positions unavailable.")

    def place(tick, sid):
        return place_at.get((int(tick), sid), (None, False))[0]

    plant_info = {}  # round -> place name of the plant
    for row in plants.itertuples(index=False):
        rn, live = round_of(row.tick)
        if rn is not None and live:
            plant_info[rn] = place(row.tick, to_sid(row.user_steamid))

    # ---------------- Per-round analysis for every player ----------------
    pstats = defaultdict(lambda: defaultdict(int))
    kast_rounds = defaultdict(set)
    rows_by = defaultdict(list)      # sid -> per-round rows (TREB's side only)
    clutches_by = defaultdict(list)  # sid -> clutch situations

    for rd in rounds:
        rn = rd["n"]
        rk = kills[kills["_round"] == rn]
        live = rk[rk["_live"]].to_dict("records")
        allk = rk.to_dict("records")

        died = set()
        traded = set()
        # Trades (live only)
        for i, k in enumerate(live):
            if k["_type"] != "enemy":
                continue
            a, v = k["_attacker_steamid"], k["_user_steamid"]
            # traded death: someone on v's team kills a soon after
            for later in live[i + 1:]:
                if later["tick"] - k["tick"] > trade_ticks:
                    break
                if later["_type"] == "enemy" and later["_user_steamid"] == a:
                    traded.add(v)
                    pstats[v]["traded_deaths"] += 1
                    pstats[later["_attacker_steamid"]]["trade_kills"] += 1
                    break

        # Opening duel
        first = next((k for k in live if k["_type"] == "enemy"), None)
        if first:
            pstats[first["_attacker_steamid"]]["opening_wins"] += 1
            pstats[first["_user_steamid"]]["opening_losses"] += 1

        kills_this = defaultdict(int)
        assisted = set()
        for k in allk:
            a, v, s = k["_attacker_steamid"], k["_user_steamid"], k["_assister_steamid"]
            pstats[v]["deaths"] += 1
            died.add(v)
            if k["_type"] == "enemy":
                pstats[a]["kills"] += 1
                kills_this[a] += 1
                if k.get("headshot"):
                    pstats[a]["headshots"] += 1
            elif k["_type"] == "teamkill":
                pstats[a]["teamkills"] += 1
            if s and team(rn, s) is not None and team(rn, s) != team(rn, v):
                pstats[s]["assists"] += 1
                assisted.add(s)
                if k.get("assistedflash"):
                    pstats[s]["flash_assists"] += 1

        for sid in all_sids:
            if team(rn, sid) not in (2, 3):
                continue
            pstats[sid]["rounds_played"] += 1
            pstats[sid]["damage"] += dmg_by.get((rn, sid), 0)
            if kills_this[sid] >= 2:
                pstats[sid][f"{min(kills_this[sid], 5)}k_rounds"] += 1
            if kills_this[sid] or sid in assisted or sid not in died or sid in traded:
                kast_rounds[sid].add(rn)

        # Round rows + clutch detection for TREB and every player on his side this round.
        my_t = rd["my_team"]
        if not my_t:
            continue
        team_vals = [equip.get((rn, s), 0) for s in all_sids if team(rn, s) == my_t]
        enemy_vals = [equip.get((rn, s), 0) for s in all_sids if team(rn, s) == 5 - my_t]
        team_avg = round(sum(team_vals) / len(team_vals)) if team_vals else None
        enemy_avg = round(sum(enemy_vals) / len(enemy_vals)) if enemy_vals else None

        for sid in [s for s in all_sids if team(rn, s) == my_t]:
            clutch = None
            if rn in roster and sid in roster[rn][my_t]:
                alive = {2: set(roster[rn][2]), 3: set(roster[rn][3])}
                for k in live:
                    alive[2].discard(k["_user_steamid"])
                    alive[3].discard(k["_user_steamid"])
                    if alive[my_t] == {sid} and alive[5 - my_t]:
                        clutch = {"round": rn, "side": rd["side"], "vs": len(alive[5 - my_t]),
                                  "won": rd["won"], "reason": rd["reason"], "kills_in_round": kills_this[sid]}
                        break
            if clutch:
                clutches_by[sid].append(clutch)

            p_kills = [k for k in allk if k["_attacker_steamid"] == sid and k["_type"] == "enemy"]
            p_death = next((k for k in allk if k["_user_steamid"] == sid), None)
            opening = None
            if first and first["_attacker_steamid"] == sid:
                opening = "won"
            elif first and first["_user_steamid"] == sid:
                opening = "lost"
            rows_by[sid].append({
                "round": rn,
                "side": rd["side"],
                "won": rd["won"],
                "win_reason": rd["reason"],
                "my_equip": equip.get((rn, sid)),
                "team_avg_equip": team_avg,
                "enemy_avg_equip": enemy_avg,
                "team_buy": buy_label(team_avg or 0, rn, half_len),
                "enemy_buy": buy_label(enemy_avg or 0, rn, half_len),
                "kills": len(p_kills),
                "kill_weapons": [k.get("weapon") for k in p_kills],
                "exit_kills": sum(1 for k in p_kills if not k["_live"]),
                "damage": dmg_by.get((rn, sid), 0),
                "died": p_death is not None,
                "death_time_s": round((p_death["tick"] - rd["start"]) / tickrate, 1) if p_death and p_death["_live"] else None,
                "killed_by": ("self/world" if p_death["_attacker_steamid"] in ("", sid) and p_death.get("weapon") != "planted_c4" else names.get(p_death["_attacker_steamid"]) or ("the bomb" if p_death.get("weapon") == "planted_c4" else "world/self")) if p_death else None,
                "killed_by_weapon": p_death.get("weapon") if p_death else None,
                "traded": (sid in traded) if p_death else None,
                "opening_duel": opening,
                "team_alive_at_start": len(roster.get(rn, {}).get(my_t, [])),
                "enemy_alive_at_start": len(roster.get(rn, {}).get(5 - my_t, [])),
                "kast": rn in kast_rounds[sid],
                "clutch": f"1v{clutch['vs']}" if clutch else None,
                "place_20s": (place(setup_tick[rn], sid)
                              if rn in setup_tick and place_at.get((setup_tick[rn], sid), (None, False))[1]
                              else None),
                "death_place": place(p_death["tick"], sid) if p_death else None,
                "killer_place": (place(p_death["tick"], p_death["_attacker_steamid"])
                                 if p_death and p_death["_attacker_steamid"] not in ("", sid) else None),
                "kill_places": [place(k["tick"], sid) for k in p_kills],
                "bomb_planted": rn in plant_info,
                "plant_place": plant_info.get(rn),
            })

    # ---------------- Summaries ----------------
    def summarise(sid):
        s = pstats[sid]
        rp = s["rounds_played"] or 0
        deaths = s["deaths"]
        ow, ol = s["opening_wins"], s["opening_losses"]
        th = thrown.get(sid, {})
        fs = flash_stats.get(sid, {"enemies_flashed": 0, "enemy_blind_seconds": 0.0, "teammates_flashed": 0})
        return {
            "name": names.get(sid),
            "steamid": sid,
            "rounds_played": rp,
            "kills": s["kills"], "deaths": deaths, "assists": s["assists"],
            "kd": round(s["kills"] / deaths, 2) if deaths else float(s["kills"]),
            "kill_death_diff": s["kills"] - deaths,
            "adr": round(s["damage"] / rp, 1) if rp else None,
            "total_damage": s["damage"],
            "headshot_pct": round(100 * s["headshots"] / s["kills"], 1) if s["kills"] else None,
            "kast_pct": round(100 * len(kast_rounds[sid]) / rp, 1) if rp else None,
            "opening_wins": ow, "opening_losses": ol,
            "opening_win_pct": round(100 * ow / (ow + ol), 1) if (ow + ol) else None,
            "trade_kills": s["trade_kills"], "traded_deaths": s["traded_deaths"],
            "traded_death_pct": round(100 * s["traded_deaths"] / deaths, 1) if deaths else None,
            "multi_kills": {k: s[f"{k}_rounds"] for k in ("2k", "3k", "4k", "5k")},
            "teamkills": s["teamkills"],
            "utility": {
                "flashes_thrown": th.get("flashes", 0), "smokes_thrown": th.get("smokes", 0),
                "he_thrown": th.get("he", 0), "molotovs_thrown": th.get("molotovs", 0),
                "decoys_thrown": th.get("decoys", 0),
                "enemies_flashed": fs["enemies_flashed"],
                "enemy_blind_seconds": round(fs["enemy_blind_seconds"], 1),
                "teammates_flashed": fs["teammates_flashed"],
                "flash_assists": s["flash_assists"],
                "utility_damage": util_dmg_by.get(sid, 0),
            },
            "bomb_plants": len(plant_rounds.get(sid, [])),
            "bomb_defuses": len(defuse_rounds.get(sid, [])),
            "aim": aim_summary(aim_by.get(sid)),
        }

    last_rn = rounds[-1]["n"]
    my_final_team = team(last_rn, target)
    scoreboard = {"my_team": [], "opponents": []}
    for sid in all_sids:
        if pstats[sid]["rounds_played"] == 0:
            continue
        # side of this player relative to target, using the last round both played
        shared = [rd["n"] for rd in rounds if team(rd["n"], sid) in (2, 3) and team(rd["n"], target) in (2, 3)]
        if not shared:
            continue
        same = team(shared[-1], sid) == team(shared[-1], target)
        scoreboard["my_team" if same else "opponents"].append(summarise(sid))
    for k in scoreboard:
        scoreboard[k].sort(key=lambda p: (-(p["adr"] or 0)))

    def detail(sid):
        """Full breakdown (summary + per-round rows) for a player on TREB's side."""
        d = summarise(sid)
        rows = rows_by.get(sid, [])
        k_df = kills[(kills["_attacker_steamid"] == sid) & (kills["_type"] == "enemy")]
        d_df = kills[kills["_user_steamid"] == sid]
        d["is_mod_roster"] = sid in roster_sids
        d["kills_by_weapon"] = k_df["weapon"].value_counts().to_dict()
        d["deaths_by_enemy_weapon"] = d_df["weapon"].value_counts().to_dict()
        d["killed_most_by"] = d_df.apply(lambda r: "the bomb" if r["weapon"] == "planted_c4" else ("self/world" if r["_attacker_steamid"] in ("", sid) else names.get(r["_attacker_steamid"], "?")), axis=1).value_counts().to_dict()
        d["avg_kill_distance"] = round(float(k_df["distance"].mean()), 1) if len(k_df) else None
        d["avg_death_distance"] = round(float(d_df["distance"].mean()), 1) if len(d_df) else None
        dts = [r["death_time_s"] for r in rows if r["death_time_s"] is not None]
        d["deaths_in_first_30s"] = sum(1 for t in dts if t <= 30)
        d["rounds_survived"] = sum(1 for r in rows if not r["died"])
        d["zero_damage_rounds"] = [r["round"] for r in rows if r["damage"] == 0]
        # Split: dying without doing damage is the costly kind; surviving a quiet round is often the role.
        d["died_without_damage_rounds"] = [r["round"] for r in rows if r["damage"] == 0 and r["died"]]
        d["quiet_survived_rounds"] = [r["round"] for r in rows if r["damage"] == 0 and not r["died"]]
        d["exit_kills"] = sum(r["exit_kills"] for r in rows)
        d["clutches"] = clutches_by.get(sid, [])
        d["clutches_won"] = sum(1 for c in d["clutches"] if c["won"])
        side_split = {}
        for side in ("T", "CT"):
            rs = [r for r in rows if r["side"] == side]
            if rs:
                side_split[side] = {
                    "rounds": len(rs), "rounds_won": sum(1 for r in rs if r["won"]),
                    "kills": sum(r["kills"] for r in rs), "deaths": sum(1 for r in rs if r["died"]),
                    "adr": round(sum(r["damage"] for r in rs) / len(rs), 1),
                    "kast_pct": round(100 * sum(1 for r in rs if r["kast"]) / len(rs), 1),
                }
        d["by_side"] = side_split
        d["rounds"] = rows
        return d

    me = detail(target)
    round_rows = me.pop("rounds")
    teammates_detail = {p["name"]: detail(p["steamid"]) for p in scoreboard["my_team"] if p["steamid"] != target}
    for p in scoreboard["my_team"]:
        p["is_mod_roster"] = p["steamid"] in roster_sids
    non_roster = [p["name"] for p in scoreboard["my_team"] if roster_sids and p["steamid"] not in roster_sids]
    if non_roster:
        log_warn(W, f"players on TREB's side who are NOT on the MOD roster (team.json): {non_roster}. "
                    f"Treat them as randoms/stand-ins, not MOD.")

    # Ranks (Premier / competitive) -- from the end-of-match rank_update event.
    # Not yet validated on a real demo: if the field names differ, a warning says so.
    ranks = {}
    try:
        ru = parser.parse_event("rank_update")
        if not ru.empty:
            for row in ru.to_dict("records"):
                sid = to_sid(row.get("user_steamid"))
                ranks[names.get(sid, sid)] = {
                    "rank_old": row.get("rank_old"), "rank_new": row.get("rank_new"),
                    "rank_change": row.get("rank_change"), "rank_type_id": row.get("rank_type_id"),
                    "num_wins": row.get("num_wins"),
                    "side": "mine" if any(p["steamid"] == sid for p in scoreboard["my_team"]) else "opponents",
                }
        if not ranks:
            log_warn(W, "no rank_update data in this demo -- ratings unavailable.")
    except Exception as e:
        log_warn(W, f"couldn't read rank_update ({e}) -- ratings unavailable.")

    # Disconnects (context for odd rounds)
    disc = safe_event(parser, "player_disconnect", W)
    disconnects = []
    for row in disc.itertuples(index=False):
        rn, _ = round_of(row.tick)
        if rn is not None and rn < last_rn:
            disconnects.append({"player": row.user_name, "round": rn,
                                "team": "mine" if team(rn, to_sid(row.user_steamid)) == team(rn, target) else "opponents"})
    if disconnects:
        log_warn(W, f"players disconnected mid-match: {disconnects}. Most reconnect; check team_alive_at_start / enemy_alive_at_start in the round table to see which rounds were really short-handed.")

    first_half_side = rounds[0]["side"]
    summary = {
        "demo_file": display_name,
        "map": map_name,
        "server": header.get("server_name"),
        "player": args.player,
        "player_resolved_name": target_name,
        "player_steamid": target,
        "team_label": args.team,
        "team_label_note": "Matchmaking demos carry no clan tag; 'my team' = the four players on TREB's side.",
        "teammates": [p["name"] for p in scoreboard["my_team"] if p["steamid"] != target],
        "opponents": [p["name"] for p in scoreboard["opponents"]],
        "tickrate": tickrate,
        "total_rounds": n_rounds,
        "score": {"my_team": my_score, "opponents": opp_score,
                  "result": "win" if my_score > opp_score else ("loss" if my_score < opp_score else "draw")},
        "started_as": first_half_side,
        "half_score": {
            "first_half": [sum(1 for r in round_rows[:half_len] if r["won"]), sum(1 for r in round_rows[:half_len] if r["won"] is False)],
            "second_half": [sum(1 for r in round_rows[half_len:] if r["won"]), sum(1 for r in round_rows[half_len:] if r["won"] is False)],
        },
        "treb": me,
        "teammates_detail": teammates_detail,
        "scoreboard": scoreboard,
        "rounds": round_rows,
        "disconnects": disconnects,
        "ranks": ranks,
        "definitions": {
            "trade_window_seconds": TRADE_WINDOW_SECONDS,
            "adr": "health damage to enemies, capped at victim's remaining hp, divided by rounds played",
            "buy_labels": "team-average equipment value at freeze end: <1500 eco, <3500 force/half, else full; rounds 1 and 13 = pistol",
            "kast": "round with a kill, assist, survival, or being traded",
            "aim": ("gun shots in live rounds (no knife, zeus or grenades). accuracy = enemy hits / shots "
                    "(hits on the same tick count once); head_hit = hits to the head / hits; first_shot = "
                    f"first shot after {FIRST_SHOT_GAP_SECONDS:g}s without firing that hit within "
                    f"{HIT_WINDOW_TICKS} ticks; moving_shot = shots fired faster than {MOVING_SPEED:g} "
                    "units/s on the ground plane"),
            "exit_kills": "kills after the round had already been decided (counted in K/D only)",
            "places": f"in-game callout names (last_place_name); place_20s = where the player was {SETUP_SECONDS}s after freeze end (None if dead); death_place / killer_place / kill_places at the kill tick",
            "bomb_planted": "a live-round plant in this round (either team); plant_place = planter's callout",
        },
        "parsed_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        gamedata = collect_game_data(parser, rounds, tickrate, W)
    except Exception as e:
        log_warn(W, f"game data: compact copy not saved ({e}). Keep the demo until this is fixed.")
        gamedata = None
    return {"header": header, "summary": summary, "warnings": W, "source_demo": display_name,
            "_gamedata": gamedata}


def write_outputs(out_dir, payload, base=None):
    s = payload["summary"]
    if base is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        map_name = (s or {}).get("map") or payload["header"].get("map_name", "unknown_map")
        base = out_dir / f"{ts}_{str(map_name).replace('/', '_')}"
    json_path = Path(f"{base}_stats.json")
    md_path = Path(f"{base}_stats.md")
    gamedata = payload.pop("_gamedata", None)
    if gamedata:
        folder = out_dir / "gamedata" / base.name
        size = write_game_data(folder, gamedata)
        payload["game_data"] = {"folder": str(folder.relative_to(out_dir)), "bytes": size,
                                "tables": gamedata["meta"]["tables"]}
        print(f"Wrote game data to {folder} ({size / 1e6:.1f} MB)")
    else:
        payload["game_data"] = None
    json_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    L = [f"# Demo stats: {payload['source_demo']}", ""]
    if payload["warnings"]:
        L.append("## Parsing warnings (read before trusting the numbers)")
        L += [f"- {w}" for w in payload["warnings"]] + [""]
    if not s:
        md_path.write_text("\n".join(L), encoding="utf-8")
        print(f"Wrote {json_path}\nWrote {md_path}")
        sys.exit(1)

    sc = s["score"]
    L += [f"Map: {s['map']}  |  Score (TREB's team first): {sc['my_team']}-{sc['opponents']} ({sc['result']})",
          f"Started as {s['started_as']}. Halves: {s['half_score']['first_half']} then {s['half_score']['second_half']}",
          f"Tick rate: {s['tickrate']}", ""]
    L.append("## Scoreboard")
    L.append("| Team | Player | K | D | A | ADR | HS% | KAST% | Opening W-L | Traded deaths | Flashes | Enemies flashed |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for side, label in (("my_team", "Mine"), ("opponents", "Opp")):
        for p in s["scoreboard"][side]:
            u = p["utility"]
            L.append(f"| {label} | {p['name']} | {p['kills']} | {p['deaths']} | {p['assists']} | {p['adr']} | "
                     f"{p['headshot_pct']} | {p['kast_pct']} | {p['opening_wins']}-{p['opening_losses']} | "
                     f"{p['traded_deaths']} | {u['flashes_thrown']} | {u['enemies_flashed']} |")
    L += ["", "## TREB round by round",
          "| Rd | Side | Won | Team buy | Enemy buy | My equip | K | Dmg | Died @s | Killed by | Traded | Opening | Clutch | Spot @20s | Died at | Bomb |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in s["rounds"]:
        died = (r["death_time_s"] if r["death_time_s"] is not None else "post") if r["died"] else "-"
        L.append(f"| {r['round']} | {r['side']} | {'W' if r['won'] else 'L'} | {r['team_buy']} | {r['enemy_buy']} | "
                 f"{r['my_equip']} | {r['kills']} | {r['damage']} | {died} | "
                 f"{(r['killed_by'] or '') + (' (' + str(r['killed_by_weapon']) + ')' if r['killed_by'] else '')} | "
                 f"{'' if r['traded'] is None else ('yes' if r['traded'] else 'no')} | {r['opening_duel'] or ''} | {r['clutch'] or ''} | "
                 f"{r.get('place_20s') or ''} | {r.get('death_place') or ''} | {(r.get('plant_place') or 'planted') if r.get('bomb_planted') else ''} |")
    L += ["", "## TREB detail", "```json", json.dumps(s["treb"], indent=2, default=str), "```"]
    for name, d in s.get("teammates_detail", {}).items():
        L += ["", f"## {name}: round by round" + ("" if d.get("is_mod_roster") else " (not on MOD roster)"),
              "| Rd | Side | Won | My equip | K | Dmg | Died @s | Killed by | Traded | Opening | Clutch | Spot @20s | Died at |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in d["rounds"]:
            died = (r["death_time_s"] if r["death_time_s"] is not None else "post") if r["died"] else "-"
            L.append(f"| {r['round']} | {r['side']} | {'W' if r['won'] else 'L'} | {r['my_equip']} | {r['kills']} | "
                     f"{r['damage']} | {died} | {r['killed_by'] or ''} | "
                     f"{'' if r['traded'] is None else ('yes' if r['traded'] else 'no')} | {r['opening_duel'] or ''} | {r['clutch'] or ''} | "
                     f"{r.get('place_20s') or ''} | {r.get('death_place') or ''} |")
    md_path.write_text("\n".join(L), encoding="utf-8")
    print(f"\nWrote {json_path}\nWrote {md_path}")
    if payload["warnings"]:
        print(f"{len(payload['warnings'])} warning(s) -- see the files above.")


if __name__ == "__main__":
    main()
