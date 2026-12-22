"""Keep private things off the public site: SteamIDs, real names, and the names of
opponents and stand-ins (players on MOD's side who aren't on the roster).

Real names live only in the local team.json ("real_names"), never in this public code.
"""

import html
import json
import re
from pathlib import Path

from .data import Match

STEAMID_RE = re.compile(r"7656\d{13}")
TEAM_JSON = Path(__file__).resolve().parents[2] / "team.json"


def teammate_real_names() -> dict[str, str]:
    """Teammates' real first names -> their handle, from the local team.json."""
    if not TEAM_JSON.exists():
        return {}
    return dict(json.loads(TEAM_JSON.read_text(encoding="utf-8")).get("teammate_real_names", {}))


def real_names() -> list[str]:
    """Real names to replace with Treb, from the local team.json."""
    if not TEAM_JSON.exists():
        return []
    return list(json.loads(TEAM_JSON.read_text(encoding="utf-8")).get("real_names", []))


_DROP_LINE = re.compile(r"^\s*(Stats file:|Demo:)")


def _word(name: str) -> re.Pattern:
    """Whole-word, case-sensitive pattern for a literal name (safe for any characters)."""
    return re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)")


def opponent_map(match: Match) -> dict[str, str]:
    opps = match.summary["scoreboard"]["opponents"]
    return {p["name"]: f"Opponent {i + 1}" for i, p in enumerate(opps)}


def stand_in_map(match: Match, roster_sids: set[str]) -> dict[str, str]:
    ins = [p for p in match.summary["scoreboard"]["my_team"] if p["steamid"] not in roster_sids]
    # In a solo game the others on his side are random teammates, not stand-ins for MOD.
    label = "Teammate" if getattr(match, "owner", None) else "Stand-in"
    return {p["name"]: f"{label} {i + 1}" for i, p in enumerate(ins)}


def display_name(match: Match, player: dict, roster_sids: set[str]) -> str:
    if player["steamid"] in roster_sids:
        # A dict maps each account (alts included) to the roster name.
        return roster_sids[player["steamid"]] if isinstance(roster_sids, dict) else player["name"]
    labels = opponent_map(match)
    if player["name"] in labels and any(p["steamid"] == player["steamid"]
                                        for p in match.summary["scoreboard"]["opponents"]):
        return labels[player["name"]]
    return stand_in_map(match, roster_sids).get(
        player["name"], "Teammate" if getattr(match, "owner", None) else "Stand-in")


def _has_letters(name: str) -> bool:
    """False only for a name made of digits (e.g. "123"): it identifies nobody, and replacing it
    in prose would corrupt real numbers, so text scrubbing and the leak check skip it. Symbol
    names are still scrubbed. Scoreboards label every player by position (Stand-in N, Opponent N)."""
    return not name.strip().isdigit()


def scrub_text(text: str, replacements: dict[str, str]) -> str:
    for name in sorted((n for n in replacements if _has_letters(n)), key=len, reverse=True):
        text = _word(name).sub(lambda _m, r=replacements[name]: r, text)
    for real in real_names():
        text = _word(real).sub("Treb", text)
    for real, handle in teammate_real_names().items():
        text = _word(real).sub(lambda _m, h=handle: h, text)
    return "\n".join(line for line in text.split("\n") if not _DROP_LINE.match(line))


def all_opponent_names(matches: list[Match]) -> set[str]:
    return {p["name"] for m in matches for p in m.summary["scoreboard"]["opponents"]}


def all_stand_in_names(matches: list[Match], roster_sids: set[str]) -> set[str]:
    return {n for m in matches for n in stand_in_map(m, roster_sids)}


def leak_check(docs_dir: Path, private_names: set[str]) -> list[str]:
    """Problems found in the built site's visible text. An empty list means clean.
    private_names: every opponent and stand-in name, none of which may appear."""
    problems = []
    patterns = [(n, _word(n)) for n in private_names if _has_letters(n)]
    for page in sorted(list(Path(docs_dir).rglob("*.html")) + list(Path(docs_dir).glob("assets/replays/*.js"))):
        text = html.unescape(re.sub(r"<[^>]+>", " ", page.read_text(encoding="utf-8")))
        rel = page.relative_to(docs_dir)
        if STEAMID_RE.search(text):
            problems.append(f"{rel}: contains a SteamID")
        for real in list(real_names()) + list(teammate_real_names()):
            if _word(real).search(text):
                problems.append(f"{rel}: contains a real name")
        for name, pat in patterns:
            if pat.search(text):
                problems.append(f"{rel}: contains opponent or stand-in name {name!r}")
    return problems
