"""Load the parser's stats files, pair them with reviews, and total them per player."""

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Match:
    match_id: str
    map: str
    stats_path: Path
    review_path: Path | None
    summary: dict
    number: int | None = None      # team match number (1 = oldest); None for solo games
    owner: str | None = None       # solo games: the slug of the MOD player whose game it is
    platform: str = "Premier"      # "Premier" or "FACEIT"
    played: str = ""               # YYYYMMDD, best known date, for ordering a player's games

    @property
    def is_solo(self) -> bool:
        return self.owner is not None


def load_notes(reports_dir: Path) -> dict:
    """Facts the demos don't hold, keyed by match ID: e.g. {"<id>": {"caller": "SandZ"}}.
    Kept locally in reports/match_notes.json. Missing file -> no notes."""
    path = Path(reports_dir) / "match_notes.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def load_matches(reports_dir: Path) -> list[Match]:
    """All parsed matches, oldest first (by match ID). Failed parses are skipped."""
    matches = []
    for stats_path in sorted(Path(reports_dir).glob("*_stats.json")):
        payload = json.loads(stats_path.read_text(encoding="utf-8"))
        summary = payload.get("summary")
        if not summary:
            print(f"WARNING: skipping {stats_path.name} (no summary -- the parse failed)")
            continue
        prefix = stats_path.name[: len("YYYYMMDD_HHMMSS")]
        reviews = sorted(stats_path.parent.glob(f"{prefix}_*_review.md"))
        matches.append(Match(
            match_id=summary["demo_file"][:21],
            map=summary["map"],
            stats_path=stats_path,
            review_path=reviews[0] if reviews else None,
            summary=summary,
        ))
    matches = sorted(matches, key=lambda m: m.match_id)
    for i, m in enumerate(matches, 1):
        m.number = i
        m.played = _played(m)
    return matches


def _played(m: Match) -> str:
    """Best date for a game: when it was played (solo uploads), when the demo was saved,
    else when it was added. YYYYMMDD."""
    for key in ("played_on", "demo_saved_at"):
        v = (m.summary.get(key) or "")[:10].replace("-", "")
        if len(v) == 8:
            return v
    return m.stats_path.name[:8]


def load_solo(reports_dir: Path) -> dict[str, list[Match]]:
    """Games a MOD player played without the team, by player slug, oldest first.
    They live in reports/solo/<slug>/ so they never reach any team number."""
    out = {}
    base = Path(reports_dir) / "solo"
    if not base.exists():
        return out
    for folder in sorted(p for p in base.iterdir() if p.is_dir()):
        games = []
        for stats_path in sorted(folder.glob("*_stats.json")):
            payload = json.loads(stats_path.read_text(encoding="utf-8"))
            summary = payload.get("summary")
            if not summary:
                print(f"WARNING: skipping {stats_path.name} (no summary -- the parse failed)")
                continue
            prefix = stats_path.name[: len("YYYYMMDD_HHMMSS")]
            reviews = sorted(stats_path.parent.glob(f"{prefix}_*_review.md"))
            platform = summary.get("platform") or "Premier"
            m = Match(match_id=f"{platform.lower()}-{folder.name}-{prefix}", map=summary["map"],
                      stats_path=stats_path, review_path=reviews[0] if reviews else None,
                      summary=summary, owner=folder.name, platform=platform)
            m.played = _played(m)
            games.append(m)
        out[folder.name] = sorted(games, key=lambda m: (m.played, m.stats_path.name))
    return out


def player_games(team: list[Match], solo: list[Match], steamids) -> list[Match]:
    """Every game one player played, team and solo, oldest first."""
    mine = [m for m in team if player_rows(m, steamids) is not None] + list(solo)
    return sorted(mine, key=lambda m: (m.played, m.number or 0, m.stats_path.name))


def match_label(m: Match) -> str:
    """'Match 5: Dust2' for team games, 'FACEIT 12 Dec: Dust2' for solo ones."""
    mp = m.map.removeprefix("de_").replace("_", " ").title()
    if m.number is not None:
        return f"Match {m.number}: {mp}"
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    day = f"{int(m.played[6:8])} {months[int(m.played[4:6]) - 1]}" if len(m.played) == 8 else ""
    return f"{m.platform if m.platform != 'Premier' else 'Solo'} {day}: {mp}".replace("  ", " ")


def load_roster(team_json: Path) -> list[dict]:
    """MOD roster with a URL slug per player (profile file stem; player-profile.md -> treb)."""
    data = json.loads(Path(team_json).read_text(encoding="utf-8"))
    roster = []
    for p in data["players"]:
        stem = Path(p["profile"]).stem
        roster.append({
            "name": p["name"],
            "steamid": str(p["steamid"]),
            # Every account the player uses: main first, then any alt accounts.
            "steamids": [str(p["steamid"]), *(str(s) for s in p.get("alt_steamids", []))],
            "slug": "treb" if stem == "player-profile" else stem,
            "profile_path": p["profile"],
        })
    return roster


def roster_sid_names(roster: list[dict]) -> dict[str, str]:
    """Every roster SteamID, alt accounts included, mapped to the player's roster name."""
    return {sid: p["name"] for p in roster for sid in p.get("steamids", [p["steamid"]])}


def player_rows(match: Match, steamid: str | list[str]) -> dict | None:
    """A MOD player's detail for one match (TREB's per-round rows live in summary.rounds).
    steamid may be one SteamID or a list of a player's accounts."""
    ids = {steamid} if isinstance(steamid, str) else set(steamid)
    s = match.summary
    if s["treb"]["steamid"] in ids:
        return dict(s["treb"], rounds=s["rounds"])
    for d in s.get("teammates_detail", {}).values():
        if d["steamid"] in ids:
            return d
    return None


def player_totals(matches: list[Match], steamid: str | list[str]) -> dict:
    keys = ["kills", "deaths", "assists", "total_damage", "opening_wins", "opening_losses",
            "trade_kills", "traded_deaths"]
    t = dict.fromkeys(keys, 0)
    t.update(matches=0, rounds=0)
    kast_rounds = 0.0
    headshots = 0.0
    for m in matches:
        d = player_rows(m, steamid)
        if d is None:
            continue
        t["matches"] += 1
        t["rounds"] += d["rounds_played"]
        for k in keys:
            t[k] += d[k]
        kast_rounds += (d["kast_pct"] or 0) * d["rounds_played"] / 100
        headshots += (d["headshot_pct"] or 0) * d["kills"] / 100
    r = t["rounds"]
    t["adr"] = round(t["total_damage"] / r, 1) if r else None
    t["kast_pct"] = round(100 * kast_rounds / r, 1) if r else None
    t["hs_pct"] = round(100 * headshots / t["kills"]) if t["kills"] else None
    return t


def motm(match: Match, roster_sids) -> dict | None:
    """Man of the match, from MOD roster players only (stand-ins can't win).

    Each player is ranked on ADR and on KAST (equal values share a rank). The lowest
    total of the two ranks wins; K/D, then ADR, break a tie. None if no roster player."""
    ps = [p for p in match.summary["scoreboard"]["my_team"] if p["steamid"] in roster_sids]
    if not ps:
        return None

    def ranks(key: str) -> list[int]:
        vals = [p[key] or 0 for p in ps]
        return [1 + sum(v > x for v in vals) for x in vals]

    adr_rank, kast_rank = ranks("adr"), ranks("kast_pct")

    def kd(p: dict) -> float:
        return p["kills"] / p["deaths"] if p["deaths"] else float(p["kills"])

    best = min(range(len(ps)),
               key=lambda i: (adr_rank[i] + kast_rank[i], -kd(ps[i]), -(ps[i]["adr"] or 0)))
    return ps[best]


def match_type(match: Match, roster: list[dict]) -> str:
    """"MOD" when all five of us played, "Part MOD" when two to four did (stand-ins or randoms
    filled the rest), "Solo" when only one of us was in the game."""
    if match.platform == "FACEIT":
        return "FACEIT"
    n = sum(1 for p in roster if player_rows(match, p.get("steamids", [p["steamid"]])) is not None)
    return "MOD" if n >= 5 else "Part MOD" if n >= 2 else "Solo"


def result(m: Match) -> str:
    """"win", "loss" or "draw" (a Premier game can end 15-15) (Treb, 28 Dec 2026)."""
    return m.summary["score"]["result"]


def record_text(wins: int, losses: int, draws: int = 0) -> str:
    """"27-22", or "27-22-1" (won-lost-drawn) once there is a draw."""
    return f"{wins}-{losses}" + (f"-{draws}" if draws else "")


def team_record(matches: list[Match]) -> dict:
    """Wins, losses and draws, overall and per map. by_map values are [won, lost, drawn]."""
    rec = {"wins": 0, "losses": 0, "draws": 0, "by_map": {}}
    key = {"win": ("wins", 0), "loss": ("losses", 1), "draw": ("draws", 2)}
    for m in matches:
        k, i = key[result(m)]
        rec[k] += 1
        rec["by_map"].setdefault(m.map, [0, 0, 0])[i] += 1
    return rec
