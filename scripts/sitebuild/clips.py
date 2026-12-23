"""Clip moments: rounds worth recording for a highlight video, found in the demo data only.

Every flag comes from the parsed numbers: kills in the round, clutches won, and, for games
with a saved copy (reports/gamedata), each kill's exact tick and its details (no-scope,
wallbang, through smoke, while blind, in the air, knife, Zeus, two kills in one shot).
Games without a saved copy still get multi-kills and clutches, with the round but no time.
"""

import json
from pathlib import Path

from .data import Match, player_rows

LEAD_IN = 5        # seconds before the first kill to start watching
QUICK = 2.0        # two kills inside this many seconds count as a quick double
MIN_SCORE = 4      # a round needs at least this to be flagged

WEAPONS = {
    "ak47": "AK-47", "m4a1": "M4A4", "m4a1_silencer": "M4A1-S", "m4a1_silencer_off": "M4A1-S",
    "awp": "AWP", "ssg08": "Scout", "deagle": "Desert Eagle", "usp_silencer": "USP-S",
    "usp_silencer_off": "USP-S", "glock": "Glock", "hkp2000": "P2000", "p250": "P250",
    "fiveseven": "Five-SeveN", "tec9": "Tec-9", "cz75a": "CZ75", "elite": "Dual Berettas",
    "revolver": "R8", "famas": "FAMAS", "galilar": "Galil", "aug": "AUG", "sg556": "SG 553",
    "mp9": "MP9", "mac10": "MAC-10", "mp7": "MP7", "mp5sd": "MP5", "ump45": "UMP-45",
    "p90": "P90", "bizon": "PP-Bizon", "nova": "Nova", "xm1014": "XM1014", "mag7": "MAG-7",
    "sawedoff": "Sawed-Off", "m249": "M249", "negev": "Negev", "g3sg1": "G3SG1",
    "scar20": "SCAR-20", "hegrenade": "HE grenade", "inferno": "molotov", "taser": "Zeus",
}
SNIPERS = {"awp", "ssg08"}
IMPACT = {"flashbang": "flashbang", "smokegrenade": "smoke grenade", "decoy": "decoy"}  # no damage but the hit


def weapon_name(w: str) -> str:
    w = str(w or "")
    if "knife" in w or w == "bayonet":
        return "knife"
    return WEAPONS.get(w, w.replace("_", " "))


def _saved(match: Match):
    """(kill events, round list, tickrate) from the saved copy, or None."""
    stem = match.stats_path.name.replace("_stats.json", "")
    folder = match.stats_path.parent / "gamedata" / stem
    path, meta = folder / "event_player_death.parquet", folder / "meta.json"
    if not (path.exists() and meta.exists()):
        return None
    import pandas as pd
    cols = ["tick", "attacker_steamid", "user_steamid", "user_team_num", "attacker_team_num", "weapon",
            "headshot", "noscope", "penetrated", "thrusmoke", "attackerblind", "attackerinair", "distance"]
    df = pd.read_parquet(path, columns=cols)
    m = json.loads(meta.read_text(encoding="utf-8"))
    return df, m.get("rounds", []), m.get("tickrate", 64)


def _clock(secs: float) -> str:
    s = max(0, int(secs))
    return f"{s // 60}:{s % 60:02d}"


def moments(match: Match, steamids) -> list[dict]:
    """The player's clip-worthy rounds in one game, in round order.
    Each: {"round", "side", "score", "what", "secs", "tick"} (secs and tick None without a saved copy)."""
    d = player_rows(match, list(steamids))
    if d is None:
        return []
    sid = str(d["steamid"])
    saved = _saved(match)
    by_round = {}
    if saved:
        df, rounds, rate = saved
        mine = df[(df["attacker_steamid"].astype(str) == sid) & (df["user_steamid"].astype(str) != sid)
                  & (df["user_team_num"] != df["attacker_team_num"])].sort_values("tick")
        for r in rounds:
            k = mine[(mine["tick"] >= r["start"]) & (mine["tick"] <= r["end"])]
            if not k.empty:
                by_round[int(r["n"])] = (k, r["start"], rate)
    out = []
    for row in d["rounds"]:
        rn = int(row["round"])
        score, bits = 0, []
        kills = int(row.get("kills") or 0)
        if kills >= 5:
            score += 10; bits.append("an ace, all 5 kills")
        elif kills == 4:
            score += 7; bits.append("4 kills")
        elif kills == 3:
            score += 4; bits.append("3 kills")
        clutch = row.get("clutch")
        if clutch and row.get("won"):
            vs = int(str(clutch).split("v")[1])
            if vs >= 2:
                score += 2 * vs + 2; bits.append(f"won a {clutch} clutch")
        if kills >= 2 and row.get("team_buy") == "eco":
            score += 2
            if bits and bits[0].endswith("kills"):
                bits[0] += " on an eco"
            else:
                bits.append(f"{kills} kills on an eco")
        if kills >= 2 and row.get("team_buy") == "pistol" and kills < 3:
            score += 1
        secs = tick = None
        if rn in by_round:
            k, start, rate = by_round[rn]
            ticks = k["tick"].tolist()
            gaps = [(b - a) / rate for a, b in zip(ticks, ticks[1:])]
            if gaps and min(gaps) <= QUICK:
                quick = min(gaps)
                score += 2
                bits.append("two kills in under a second" if quick < 1 else f"two kills in {quick:.1f} seconds")
            if len(set(ticks)) < len(ticks):
                score += 4; bits.append("two kills with one shot")
            for _, e in k.iterrows():
                w = str(e["weapon"])
                if bool(e["noscope"]) and w in SNIPERS:
                    score += 4; bits.append(f"a no-scope {weapon_name(w)} kill")
                if int(e["penetrated"] or 0) > 0:
                    score += 4; bits.append(f"a wallbang with the {weapon_name(w)}")
                if bool(e["thrusmoke"]):
                    score += 3; bits.append("a kill through a smoke")
                if bool(e["attackerblind"]):
                    score += 3; bits.append("a kill while flashed")
                if bool(e["attackerinair"]) and w not in ("hegrenade", "inferno"):
                    score += 3; bits.append("a kill in mid-air")
                if weapon_name(w) == "knife":
                    score += 5; bits.append("a knife kill")
                if w == "taser":
                    score += 4; bits.append("a Zeus kill")
                if w in IMPACT:  # the grenade itself hit him: rare, and always worth a clip
                    score += 5; bits.append(f"a kill with a {IMPACT[w]} hit")
                if w in SNIPERS and float(e["distance"] or 0) >= 60 and bool(e["headshot"]):
                    score += 1
            first = ticks[0]
            secs = (first - start) / rate
            tick = max(start, int(first - LEAD_IN * rate))
        if score < MIN_SCORE:
            continue
        # One line, most important first, no repeats.
        seen, uniq = set(), []
        for b in bits:
            if b not in seen:
                seen.add(b); uniq.append(b)
        guns = sorted({weapon_name(w) for w in (row.get("kill_weapons") or [])} - {"knife"})
        what = uniq[0] if len(uniq) == 1 else ", ".join(uniq[:-1]) + " and " + uniq[-1]
        what = what[:1].upper() + what[1:]
        if guns and kills >= 2:
            what += f" ({', '.join(guns)})"
        out.append({"round": rn, "side": row.get("side"), "score": score, "what": what,
                    "won": bool(row.get("won")), "secs": secs, "tick": tick,
                    "clock": _clock(secs) if secs is not None else None})
    return out


def best(matches: list[Match], steamids, n: int = 10) -> list[tuple[Match, dict]]:
    """The player's top clip moments across the games given (oldest first): (match, moment),
    biggest first, newer first on a tie."""
    allm = [(i, m, c) for i, m in enumerate(matches) for c in moments(m, steamids)]
    allm.sort(key=lambda x: (-x[2]["score"], -x[0]))
    return [(m, c) for _, m, c in allm[:n]]
