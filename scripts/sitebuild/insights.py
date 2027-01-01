"""Extra stats computed from the parser's stats files. Nothing here is estimated:
every number is counted from the demo data, or uses a published formula.

- HLTV Rating 1.0 (published formula; an average player scores about 1.00).
- Server placing 1 to 10 (10 = best rating in the server that game).
- Round win % after the first kill / first death, by buy type, by caller.
- Damage in won vs lost rounds, untraded early deaths.
- Post-plant and retake win %, positions: only demos parsed after 2026-12-16
  carry the bomb and place fields, so older demos are skipped for these.
"""

from collections import Counter

from .data import Match

EARLY_DEATH_SECONDS = 30


# ---------- HLTV Rating 1.0 ----------

def rating_parts(p: dict) -> dict | None:
    """The pieces of Rating 1.0 for one player-game, for showing the working."""
    r = p.get("rounds_played") or 0
    if not r:
        return None
    mk = p.get("multi_kills") or {}
    n2, n3, n4, n5 = (mk.get(k, 0) for k in ("2k", "3k", "4k", "5k"))
    n1 = max(0, p["kills"] - (2 * n2 + 3 * n3 + 4 * n4 + 5 * n5))
    points = n1 + 4 * n2 + 9 * n3 + 16 * n4 + 25 * n5
    kill = p["kills"] / r / 0.679
    survival = (r - p["deaths"]) / r / 0.317
    multi = points / r / 1.277
    return {"rounds": r, "kills": p["kills"], "survived": r - p["deaths"],
            "counts": [n1, n2, n3, n4, n5], "points": points,
            "kill": kill, "survival": survival, "multi": multi,
            "rating": (kill + 0.7 * survival + multi) / 2.7}


def rating1(p: dict) -> float | None:
    """HLTV Rating 1.0: (KillRating + 0.7 x SurvivalRating + MultiKillRating) / 2.7.

    Each part is the player's per-round number divided by the formula's average
    (0.679 kills, 0.317 survival, 1.277 multi-kill points). Multi-kill points:
    1, 4, 9, 16, 25 for a round with 1 to 5 kills. Single-kill rounds are kills
    left over after the 2k to 5k rounds."""
    r = p.get("rounds_played") or 0
    if not r:
        return None
    mk = p.get("multi_kills") or {}
    n2, n3, n4, n5 = (mk.get(k, 0) for k in ("2k", "3k", "4k", "5k"))
    n1 = max(0, p["kills"] - (2 * n2 + 3 * n3 + 4 * n4 + 5 * n5))
    kill_rating = p["kills"] / r / 0.679
    survival_rating = (r - p["deaths"]) / r / 0.317
    multi_rating = (n1 + 4 * n2 + 9 * n3 + 16 * n4 + 25 * n5) / r / 1.277
    return (kill_rating + 0.7 * survival_rating + multi_rating) / 2.7


def career_rating(matches: list[Match], steamids) -> float | None:
    """Rating 1.0 over several games, from the player's summed kills, deaths, rounds
    and multi-kill rounds (not an average of per-game ratings)."""
    ids = set(steamids)
    tot = {"kills": 0, "deaths": 0, "rounds_played": 0,
           "multi_kills": {"2k": 0, "3k": 0, "4k": 0, "5k": 0}}
    for m in matches:
        for p in m.summary["scoreboard"]["my_team"]:
            if p["steamid"] in ids:
                for k in ("kills", "deaths", "rounds_played"):
                    tot[k] += p[k]
                for k in tot["multi_kills"]:
                    tot["multi_kills"][k] += (p.get("multi_kills") or {}).get(k, 0)
    return rating1(tot)


def server_placings(match: Match) -> dict[str, dict]:
    """Each player's Rating 1.0 and place in the server: rank 1 = best.
    score runs 10 (best) to 1 (worst), spread evenly if the server had other than 10."""
    sb = match.summary["scoreboard"]
    players = [p for p in sb["my_team"] + sb["opponents"] if rating1(p) is not None]
    ordered = sorted(players, key=lambda p: -rating1(p))
    n = len(ordered)
    out = {}
    for i, p in enumerate(ordered):
        score = 10 if n == 1 else round(1 + 9 * (n - 1 - i) / (n - 1))
        out[p["steamid"]] = {"rating": round(rating1(p), 2), "rank": i + 1, "of": n, "score": score}
    return out


# ---------- Per-round helpers ----------

def _side_rows(match: Match) -> list[tuple[str, list[dict]]]:
    """(steamid, round rows) for every player on MOD's side, TREB first."""
    s = match.summary
    out = [(s["treb"]["steamid"], s["rounds"])]
    out += [(d["steamid"], d.get("rounds", [])) for d in s.get("teammates_detail", {}).values()]
    return out


def _player_rows(matches: list[Match], steamids) -> list[dict]:
    ids = set(steamids)
    return [r for m in matches for sid, rows in _side_rows(m) if sid in ids for r in rows]


# ---------- Opening duels and round wins ----------

def opening_record(matches: list[Match]) -> dict:
    """Round wins after MOD got the first kill, and after MOD lost the first player.
    Values are [rounds won, rounds]."""
    rec = {"first_kill": [0, 0], "first_death": [0, 0]}
    for m in matches:
        result = {r["round"]: r["won"] for r in m.summary["rounds"]}
        first = {}
        for _sid, rows in _side_rows(m):
            for r in rows:
                if r.get("opening_duel") == "won":
                    first[r["round"]] = "first_kill"
                elif r.get("opening_duel") == "lost":
                    first[r["round"]] = "first_death"
        for rn, kind in first.items():
            if result.get(rn) is None:
                continue
            rec[kind][1] += 1
            rec[kind][0] += 1 if result[rn] else 0
    return rec


def player_opening_record(matches: list[Match], steamids) -> dict:
    """For one player: the team's round wins when he won / lost the opening duel."""
    rec = {"won": [0, 0], "lost": [0, 0]}
    for r in _player_rows(matches, steamids):
        o = r.get("opening_duel")
        if o in rec and r["won"] is not None:
            rec[o][1] += 1
            rec[o][0] += 1 if r["won"] else 0
    return rec


# ---------- Economy ----------

BUY_ORDER = ["Pistol", "Full buy vs full buy", "Full buy vs force / half buy", "Full buy vs eco",
             "Force / half buy", "Eco"]


def buy_record(matches: list[Match]) -> dict:
    """Round wins by MOD's buy (team-average equipment at freeze end). [won, rounds]."""
    rec = {k: [0, 0] for k in BUY_ORDER}
    for m in matches:
        for r in m.summary["rounds"]:
            tb, eb = r.get("team_buy"), r.get("enemy_buy")
            if tb == "pistol":
                key = "Pistol"
            elif tb == "full":
                key = {"full": "Full buy vs full buy", "eco": "Full buy vs eco"}.get(
                    eb, "Full buy vs force / half buy")
            elif tb == "force/half":
                key = "Force / half buy"
            elif tb == "eco":
                key = "Eco"
            else:
                continue
            if r["won"] is None:
                continue
            rec[key][1] += 1
            rec[key][0] += 1 if r["won"] else 0
    return rec


# ---------- Player: when it matters ----------

def won_lost_damage(matches: list[Match], steamids) -> dict:
    """Average damage per round in rounds MOD won and in rounds MOD lost."""
    won = [r["damage"] for r in _player_rows(matches, steamids) if r["won"] is True]
    lost = [r["damage"] for r in _player_rows(matches, steamids) if r["won"] is False]
    return {"won": round(sum(won) / len(won), 1) if won else None,
            "lost": round(sum(lost) / len(lost), 1) if lost else None,
            "won_rounds": len(won), "lost_rounds": len(lost)}


def untraded_early_deaths(matches: list[Match], steamids) -> dict:
    """Deaths in the first 30 seconds of a round that no teammate traded."""
    rows = _player_rows(matches, steamids)
    count = sum(1 for r in rows if r.get("died") and r.get("death_time_s") is not None
                and r["death_time_s"] <= EARLY_DEATH_SECONDS and r.get("traded") is False)
    return {"count": count, "deaths": sum(1 for r in rows if r.get("died")), "rounds": len(rows)}


# ---------- Caller ----------

def callers(note) -> dict:
    """Who called each side: {"CT": name, "T": name}. A note has either "caller" (one caller for
    the game) or "caller_ct" and "caller_t" (Treb, 1 Jan 2027: one caller per side)."""
    note = note or {}
    if note.get("caller"):
        return {"CT": note["caller"], "T": note["caller"]}
    return {side: note[key] for side, key in (("CT", "caller_ct"), ("T", "caller_t")) if note.get(key)}


def caller_record(matches: list[Match], notes: dict) -> dict:
    """Matches and rounds won per caller, for matches where the caller is recorded
    in reports/match_notes.json. Unrecorded matches are left out, not guessed.
    A game with one caller per side counts for both callers ("shared"), and each caller
    gets only the rounds of the side he called."""
    rec = {}
    for m in matches:
        by_side = callers(notes.get(m.match_id))
        if not by_side:
            continue
        who = sorted(set(by_side.values()))
        rows = [r for r in m.summary["rounds"] if r["won"] is not None]
        for caller in who:
            c = rec.setdefault(caller, {"matches": [0, 0], "rounds": [0, 0], "drawn": 0, "shared": 0})
            c["matches"][1] += 1
            c["matches"][0] += 1 if m.summary["score"]["result"] == "win" else 0
            c["drawn"] += m.summary["score"]["result"] == "draw"
            c["shared"] += len(who) > 1
            mine = [r for r in rows if by_side.get(r["side"]) == caller]
            c["rounds"][1] += len(mine)
            c["rounds"][0] += sum(1 for r in mine if r["won"])
    return rec


# ---------- Bomb (newer demos only) ----------

def bomb_record(matches: list[Match]) -> dict | None:
    """Post-plant win % (MOD on T, bomb planted) and retake win % (MOD on CT, bomb
    planted). None if no demo has bomb data yet."""
    rec = {"post_plant": [0, 0], "retake": [0, 0]}
    seen = False
    for m in matches:
        for r in m.summary["rounds"]:
            if "bomb_planted" not in r or r["won"] is None:
                continue
            seen = True
            if not r["bomb_planted"]:
                continue
            key = "post_plant" if r["side"] == "T" else "retake"
            rec[key][1] += 1
            rec[key][0] += 1 if r["won"] else 0
    return rec if seen else None


# ---------- Positions (newer demos only) ----------

def positions(matches: list[Match], steamids) -> dict:
    """Per map and side: where the player was 20 seconds into the round (setup),
    and where he died. Place names are the game's own callouts. Most common first."""
    ids = set(steamids)
    acc = {}
    for m in matches:
        for sid, rows in _side_rows(m):
            if sid not in ids:
                continue
            for r in rows:
                if not r.get("place_20s") and not r.get("death_place"):
                    continue
                d = acc.setdefault(m.map, {}).setdefault(r["side"], {"setup": Counter(), "deaths": Counter()})
                if r.get("place_20s"):
                    d["setup"][r["place_20s"]] += 1
                if r.get("died") and r.get("death_place"):
                    d["deaths"][r["death_place"]] += 1
    return {mp: {side: {k: c.most_common() for k, c in v.items()} for side, v in sides.items()}
            for mp, sides in acc.items()}


# ---------- Full player numbers (all games) ----------

def player_detail(matches: list[Match], steamids) -> dict:
    """Totals across every game the player played: multi-kills, clutches, utility,
    AWP kills, early and zero-damage deaths, and each side's ADR and KAST."""
    from .data import player_rows
    ids = list(steamids)
    t = {"games": 0, "rounds": 0, "kills": 0, "deaths": 0, "mk": {"2k": 0, "3k": 0, "4k": 0, "5k": 0},
         "clutch_won": 0, "clutch_tries": 0, "small_won": 0, "small_tries": 0,
         "flashes": 0, "enemies_flashed": 0, "team_flashed": 0, "util_dmg": 0, "awp": 0,
         "early_deaths": 0, "zero_dmg_deaths": 0,
         "side": {s: {"rounds": 0, "dmg": 0.0, "kast": 0.0} for s in ("T", "CT")}}
    for m in matches:
        d = player_rows(m, ids)
        if d is None:
            continue
        t["games"] += 1
        t["rounds"] += d["rounds_played"]
        t["kills"] += d["kills"]
        t["deaths"] += d["deaths"]
        for k in t["mk"]:
            t["mk"][k] += (d.get("multi_kills") or {}).get(k, 0)
        for c in d.get("clutches") or []:
            t["clutch_tries"] += 1
            t["clutch_won"] += bool(c.get("won"))
            if c.get("vs", 9) <= 2:
                t["small_tries"] += 1
                t["small_won"] += bool(c.get("won"))
        u = d.get("utility") or {}
        t["flashes"] += u.get("flashes_thrown", 0)
        t["enemies_flashed"] += u.get("enemies_flashed", 0)
        t["team_flashed"] += u.get("teammates_flashed", 0)
        t["util_dmg"] += u.get("utility_damage", 0)
        t["awp"] += (d.get("kills_by_weapon") or {}).get("awp", 0)
        rows = d.get("rounds") or []
        t["early_deaths"] += sum(1 for r in rows if r.get("died") and r.get("death_time_s") is not None
                                 and r["death_time_s"] <= EARLY_DEATH_SECONDS)
        t["zero_dmg_deaths"] += sum(1 for r in rows if r.get("died") and not r.get("damage"))
        for s, v in (d.get("by_side") or {}).items():
            if s in t["side"] and v.get("rounds"):
                t["side"][s]["rounds"] += v["rounds"]
                t["side"][s]["dmg"] += (v.get("adr") or 0) * v["rounds"]
                t["side"][s]["kast"] += (v.get("kast_pct") or 0) * v["rounds"] / 100
    return t


def by_map(matches: list[Match], steamids) -> dict:
    """map -> {"games", "won", "lost", "adr", "rating"} for the player's games on it."""
    from .data import player_rows
    ids = list(steamids)
    out = {}
    for mp in sorted({m.map for m in matches}):
        mine = [m for m in matches if m.map == mp and player_rows(m, ids)]
        if not mine:
            continue
        rounds = sum(player_rows(m, ids)["rounds_played"] for m in mine)
        dmg = sum(player_rows(m, ids)["total_damage"] for m in mine)
        won = sum(1 for m in mine if m.summary["score"]["result"] == "win")
        drawn = sum(1 for m in mine if m.summary["score"]["result"] == "draw")
        out[mp] = {"games": len(mine), "won": won, "lost": len(mine) - won - drawn, "drawn": drawn,
                   "adr": dmg / rounds if rounds else None, "rating": career_rating(mine, ids)}
    return out


def play_style(matches: list[Match], steamids) -> dict:
    """Per side, on full-buy rounds: how often he takes the first fight, how often he
    wins it, how often he survives, and the median time he dies."""
    rows = [r for r in _player_rows(matches, steamids) if r.get("team_buy") == "full"]
    out = {}
    for side in ("T", "CT"):
        rs = [r for r in rows if r.get("side") == side]
        if not rs:
            continue
        duels = [r for r in rs if r.get("opening_duel") in ("won", "lost")]
        won = sum(1 for r in duels if r["opening_duel"] == "won")
        times = sorted(r["death_time_s"] for r in rs if r.get("died") and r.get("death_time_s") is not None)
        mid = len(times) // 2
        median = None if not times else (times[mid] if len(times) % 2 else (times[mid - 1] + times[mid]) / 2)
        out[side] = {"rounds": len(rs), "duels": len(duels), "duels_won": won,
                     "survived": sum(1 for r in rs if not r.get("died")), "median_death": median}
    return out


def premier_in(match: Match, steamids):
    """The player's Premier rating recorded in this game, or None."""
    ids = set(steamids)
    ranks = match.summary.get("ranks") or {}
    sb = match.summary["scoreboard"]
    for p in sb["my_team"] + sb["opponents"]:
        if p["steamid"] in ids:
            v = ranks.get(p["name"]) or {}
            if v.get("rank_new"):
                return v["rank_new"]
    return None


def premier_change(match: Match, steamids):
    """How much the player's Premier rating went up or down in this game, or None if not recorded."""
    ids = set(steamids)
    ranks = match.summary.get("ranks") or {}
    sb = match.summary["scoreboard"]
    for p in sb["my_team"] + sb["opponents"]:
        if p["steamid"] in ids:
            v = ranks.get(p["name"]) or {}
            if v.get("rank_new") and v.get("rank_change") is not None:
                return round(v["rank_change"])
    return None


def latest_premier(matches: list[Match], steamids):
    """(rating, match) from the newest demo that recorded the player's Premier rating."""
    ids = set(steamids)
    for m in reversed(matches):
        ranks = m.summary.get("ranks") or {}
        sb = m.summary["scoreboard"]
        names = {p["name"] for p in sb["my_team"] + sb["opponents"] if p["steamid"] in ids}
        for name in names:
            v = ranks.get(name) or {}
            if v.get("rank_new"):
                return v["rank_new"], m
    return None, None


def aim_totals(matches: list[Match], steamids) -> dict:
    """Summed aim counts over the games that recorded them (newer demos only)."""
    ids = set(steamids)
    keys = ("shots", "hits", "head_hits", "first_shots", "first_shot_hits", "shots_with_speed", "moving_shots")
    t = dict.fromkeys(keys, 0)
    t["games"] = 0
    for m in matches:
        for p in m.summary["scoreboard"]["my_team"]:
            if p["steamid"] in ids and p.get("aim"):
                t["games"] += 1
                for k in keys:
                    t[k] += p["aim"].get(k, 0)
    return t


# ---------- Premier estimate from performance ----------
# FACEIT levels against Premier: Refrag's community table (published 23 Oct 2024). There
# is no official conversion, so this is a rough guide only. Gaps in the published table
# (6,000-7,000 and 8,000-9,000) go to the lower level.
FACEIT_GUIDE = [(3000, 1), (5000, 2), (7000, 3), (9000, 4), (10000, 5), (12000, 6),
                (15000, 7), (17000, 8), (20000, 9)]
FACEIT_GUIDE_SOURCE = "Refrag's community table (October 2024)"


def faceit_guide(premier: float) -> str:
    for upper, level in FACEIT_GUIDE:
        if premier < upper:
            return str(level)
    return "10"


def _lobby_rows(matches: list[Match]):
    """(match, player row, his Premier going in, lobby average Premier, lobby average ADR)
    for every rated player in games where at least 6 players were rated."""
    for m in matches:
        ranks = m.summary.get("ranks") or {}
        sb = m.summary["scoreboard"]
        players = sb["my_team"] + sb["opponents"]
        rated = {p["steamid"]: (ranks.get(p["name"]) or {}).get("rank_old") for p in players}
        rated = {s: v for s, v in rated.items() if v}
        if len(rated) < 6:
            continue
        lobby = sum(rated.values()) / len(rated)
        adrs = [p["adr"] for p in players if p.get("adr") is not None]
        lobby_adr = sum(adrs) / len(adrs)
        for p in players:
            yield m, p, rated.get(p["steamid"]), lobby, lobby_adr


def premier_model(matches: list[Match]) -> dict | None:
    """How performance changes with Premier in our lobbies: straight-line fits of Rating 1.0
    and of ADR-above-the-lobby against Premier-above-the-lobby, over every rated player."""
    xs, rs, ds = [], [], []
    for _m, p, prem, lobby, lobby_adr in _lobby_rows(matches):
        r = rating1(p)
        if prem and r is not None and p.get("adr") is not None:
            xs.append(prem - lobby)
            rs.append(r)
            ds.append(p["adr"] - lobby_adr)
    n = len(xs)
    if n < 30:
        return None
    mx = sum(xs) / n

    def fit(ys):
        my = sum(ys) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        syy = sum((y - my) ** 2 for y in ys)
        slope = sxy / sxx
        return {"slope": slope, "intercept": my - slope * mx,
                "r": sxy / (sxx * syy) ** 0.5 if syy else 0.0}

    games = len({m.match_id for m, *_ in _lobby_rows(matches)})
    return {"n": n, "games": games, "rating": fit(rs), "adr": fit(ds)}


def premier_estimate(matches: list[Match], steamids, model: dict | None) -> dict | None:
    """What Premier rating usually goes with how he plays, judged against his own lobbies.

    For each rated game: how far his Rating 1.0 and his ADR were above or below what an
    average player in that lobby gets, turned into Premier points with the model's slopes,
    and added to that lobby's average Premier. The estimate averages both measures over
    all his rated games; the band is one standard error either side."""
    if not model:
        return None
    ids = set(steamids)
    per_game = []
    lobbies, ratings, adr_gaps = [], [], []
    for m, p, _prem, lobby, lobby_adr in _lobby_rows(matches):
        if p["steamid"] not in ids:
            continue
        r = rating1(p)
        if r is None or p.get("adr") is None:
            continue
        by_rating = lobby + (r - model["rating"]["intercept"]) / model["rating"]["slope"]
        by_adr = lobby + ((p["adr"] - lobby_adr) - model["adr"]["intercept"]) / model["adr"]["slope"]
        per_game.append((by_rating + by_adr) / 2)
        lobbies.append(lobby)
        ratings.append(by_rating)
        adr_gaps.append(by_adr)
    n = len(per_game)
    if n < 5:
        return None
    mean = sum(per_game) / n
    sd = (sum((v - mean) ** 2 for v in per_game) / (n - 1)) ** 0.5
    se = sd / n ** 0.5
    rnd = lambda v: int(round(v / 100.0)) * 100
    # The rough guide: the middle half of his games (from the quarter mark to the three-quarter
    # mark), rounded to the nearest 1,000. Wide on purpose: the link between rating and play in
    # our lobbies is loose, and Rating 1.0 and ADR read entry players high and anchors low.
    srt = sorted(per_game)
    q = lambda f: srt[min(n - 1, int(f * (n - 1) + 0.5))]
    r1k = lambda v: max(0, int(round(v / 1000.0)) * 1000)
    return {"games": n, "estimate": rnd(mean), "low": rnd(mean - se), "high": rnd(mean + se),
            "guide_low": r1k(q(0.25)), "guide_high": r1k(q(0.75)),
            "faceit_guide_low": faceit_guide(q(0.25)), "faceit_guide_high": faceit_guide(q(0.75)),
            "lobby": rnd(sum(lobbies) / n), "by_rating": rnd(sum(ratings) / n),
            "by_adr": rnd(sum(adr_gaps) / n), "faceit": faceit_guide(mean),
            "faceit_low": faceit_guide(mean - se), "faceit_high": faceit_guide(mean + se)}


def lobby_strength(match: Match) -> dict | None:
    """Average Premier going into the game: the whole server, our side and theirs.
    Only rated players count (unranked show 0); None when fewer than 6 were rated."""
    ranks = match.summary.get("ranks") or {}
    sb = match.summary["scoreboard"]

    def rated(players):
        return [v for v in ((ranks.get(p["name"]) or {}).get("rank_old") for p in players) if v]
    mine, theirs = rated(sb["my_team"]), rated(sb["opponents"])
    if len(mine) + len(theirs) < 6:
        return None
    avg = lambda xs: round(sum(xs) / len(xs)) if xs else None
    return {"all": avg(mine + theirs), "mod": avg(mine), "opp": avg(theirs),
            "rated": len(mine) + len(theirs)}



# Ranges of the other team's average Premier, for win rate against stronger and weaker teams.
OPP_BANDS = ((None, 14000, "Under 14,000"), (14000, 15000, "14,000s"),
             (15000, 16000, "15,000s"), (16000, None, "16,000 and up"))


def opponent_bands(matches: list[Match]) -> list[dict]:
    """Games and wins by the other team's average Premier going in. Games where too few
    players were rated (lobby_strength is None) are left out."""
    out = [{"lo": lo, "hi": hi, "label": label, "games": 0, "won": 0} for lo, hi, label in OPP_BANDS]
    for m in matches:
        opp = (lobby_strength(m) or {}).get("opp")
        if not opp:
            continue
        b = next(b for b in out if (b["lo"] or 0) <= opp < (b["hi"] or 10 ** 9))
        b["games"] += 1
        b["won"] += m.summary["score"]["result"] == "win"
    return out

# Fewer games than this and a number is a guide only. Measured on our own demos: over 20 games a
# player's average ADR can still be out by about 6 and his Rating 1.0 by about 0.16 through luck alone.
SAMPLE_MIN = 20
# Form compares his last SAMPLE_MIN games with the SAMPLE_MIN before them. Luck alone can move a
# 20-game average Rating 1.0 by about 0.2 between two such spells, so smaller changes count as steady.
FORM_STEP = 0.2
GUIDE_LAST = 10  # a rough recent guide, shown until full form switches on


def form(matches: list[Match], steamids, last: int = SAMPLE_MIN) -> dict | None:
    """His last `last` games against the `last` games before them: Rating 1.0, ADR and placing.
    Until he has 2 * last games, returns {"building": True, "games": n, "need": 2 * last}."""
    from .data import player_rows
    ids = list(steamids)
    rows = []
    for m in matches:
        d = player_rows(m, ids)
        if d is None:
            continue
        pl = server_placings(m).get(d["steamid"])
        rows.append((pl["rating"] if pl else None, d["adr"], pl["score"] if pl else None))
    if not rows:
        return None
    def avg(rs, i):
        xs = [r[i] for r in rs if r[i] is not None]
        return sum(xs) / len(xs) if xs else None
    if len(rows) < 2 * last:
        ten, n = rows[-GUIDE_LAST:], len(rows)
        return {"building": True, "games": n, "need": 2 * last, "last": last, "guide": len(ten),
                "rating": (avg(ten, 0), avg(rows, 0)), "adr": (avg(ten, 1), avg(rows, 1)),
                "placing": (avg(ten, 2), avg(rows, 2))}
    recent, before = rows[-last:], rows[-2 * last:-last]
    r_recent, r_before = avg(recent, 0), avg(before, 0)
    diff = r_recent - r_before
    trend = "Up" if diff >= FORM_STEP else "Down" if diff <= -FORM_STEP else "Steady"
    return {"last": last, "games": len(rows), "trend": trend,
            "rating": (r_recent, r_before), "adr": (avg(recent, 1), avg(before, 1)),
            "placing": (avg(recent, 2), avg(before, 2))}


def side_trends(matches: list[Match]) -> dict:
    """Per map: T and CT rounds won across all games, and in the latest game on that map."""
    out = {}
    for m in matches:
        d = out.setdefault(m.map, {"games": 0, "T": [0, 0], "CT": [0, 0], "latest": None})
        d["games"] += 1
        last = {"T": [0, 0], "CT": [0, 0]}
        for r in m.summary["rounds"]:
            side = r["side"]
            if side not in ("T", "CT"):
                continue
            d[side][0] += bool(r["won"]); d[side][1] += 1
            last[side][0] += bool(r["won"]); last[side][1] += 1
        d["latest"] = last
    return out


# ---------- Caller page: where each player starts the round, by map and side ----------

def spots(matches: list[Match], mp: str, side: str, roster: list[dict]) -> dict:
    """Where each MOD player stood 20 seconds into the round on one map and side, and how
    those rounds went. Only games that recorded positions count. Built fresh from the
    demos at every build, so it always covers every game.
    {"games": n, "games_with_positions": n, "plants": {"A": [won, n], "B": [won, n]},
     "players": [{"name", "rounds", "spots": [{"place", "rounds", "won", "early", "kills"}]}]}"""
    games = [m for m in matches if m.map == mp]
    with_pos = [m for m in games if any(r.get("place_20s") for _, rows in _side_rows(m) for r in rows)]
    plants = {"A": [0, 0], "B": [0, 0]}
    for m in with_pos:
        for r in m.summary["rounds"]:
            site = {"BombsiteA": "A", "BombsiteB": "B"}.get(r.get("plant_place") or "")
            if r.get("side") == side and r.get("bomb_planted") and site:
                plants[site][1] += 1
                plants[site][0] += bool(r.get("won"))
    players = []
    for p in roster:
        ids = set(p.get("steamids", [p["steamid"]]))
        acc: dict[str, dict] = {}
        for m in with_pos:
            for sid, rows in _side_rows(m):
                if sid not in ids:
                    continue
                for r in rows:
                    if r.get("side") != side or not r.get("place_20s"):
                        continue
                    s = acc.setdefault(r["place_20s"], {"place": r["place_20s"], "rounds": 0, "won": 0,
                                                        "early": 0, "kills": 0})
                    s["rounds"] += 1
                    s["won"] += bool(r.get("won"))
                    s["kills"] += r.get("kills") or 0
                    s["early"] += bool(r.get("died") and r.get("death_time_s") is not None
                                       and r["death_time_s"] <= EARLY_DEATH_SECONDS)
        if acc:
            ordered = sorted(acc.values(), key=lambda s: (-s["rounds"], -s["won"]))
            players.append({"name": p["name"], "slug": p.get("slug"), "rounds": sum(s["rounds"] for s in ordered), "spots": ordered})
    players.sort(key=lambda pl: -pl["spots"][0]["rounds"])
    return {"games": len(games), "games_with_positions": len(with_pos), "plants": plants, "players": players}
