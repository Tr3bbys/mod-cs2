"""Keep private things off the public site: SteamIDs, real names, opponents' names.

Real names live only in the local team.json ("real_names"), never in this public code.
"""

import html
import json
import re
from pathlib import Path

from .data import Match

STEAMID_RE = re.compile(r"7656\d{13}")
TEAM_JSON = Path(__file__).resolve().parents[2] / "team.json"


def real_names() -> list[str]:
    """Real names to replace with TREB, from the local team.json."""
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


def display_name(match: Match, player: dict, roster_sids: set[str]) -> str:
    if player["steamid"] in roster_sids:
        return player["name"]
    labels = opponent_map(match)
    if player["name"] in labels and any(p["steamid"] == player["steamid"]
                                        for p in match.summary["scoreboard"]["opponents"]):
        return labels[player["name"]]
    return "Stand-in"


def scrub_text(text: str, replacements: dict[str, str]) -> str:
    for name in sorted(replacements, key=len, reverse=True):
        text = _word(name).sub(lambda _m, r=replacements[name]: r, text)
    for real in real_names():
        text = _word(real).sub("TREB", text)
    return "\n".join(line for line in text.split("\n") if not _DROP_LINE.match(line))


def all_opponent_names(matches: list[Match]) -> set[str]:
    return {p["name"] for m in matches for p in m.summary["scoreboard"]["opponents"]}


def leak_check(docs_dir: Path, opponent_names: set[str]) -> list[str]:
    """Problems found in the built site's visible text. An empty list means clean."""
    problems = []
    patterns = [(n, _word(n)) for n in opponent_names]
    for page in sorted(Path(docs_dir).rglob("*.html")):
        text = html.unescape(re.sub(r"<[^>]+>", " ", page.read_text(encoding="utf-8")))
        rel = page.relative_to(docs_dir)
        if STEAMID_RE.search(text):
            problems.append(f"{rel}: contains a SteamID")
        for real in real_names():
            if _word(real).search(text):
                problems.append(f"{rel}: contains a real name")
        for name, pat in patterns:
            if pat.search(text):
                problems.append(f"{rel}: contains opponent name {name!r}")
    return problems
