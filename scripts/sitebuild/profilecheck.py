"""Build check: the profiles say how many games they cover ("Based on all 41 games", "Based on
the 30 of 41 games he played"). When demos are added and a profile isn't rewritten, this warns
(Treb, 24 Dec 2026)."""
import re
from pathlib import Path

from sitebuild import data

_ALL = re.compile(r"Based on all (\d+) games")
_PART = re.compile(r"Based on the (\d+) of (\d+) games")


def check_text(name: str, text: str, played: int, total: int) -> str | None:
    """A warning if the profile's game count is out of date, else None."""
    if m := _PART.search(text):
        said_played, said_total = int(m.group(1)), int(m.group(2))
    elif m := _ALL.search(text):
        said_played = said_total = int(m.group(1))
    else:
        return f"{name}: no 'Based on ... games' line found, so its game count can't be checked"
    if (said_played, said_total) == (played, total):
        return None
    want = f"all {total}" if played == total else f"the {played} of {total}"
    return f"{name}: says {m.group(0)[9:]}, should be based on {want} games"


def stale_profiles(root: Path, matches: list, roster: list[dict]) -> list[str]:
    """Warnings for every profile (each player's and the team's) whose game count is out of date."""
    total = len(matches)
    out = []
    for p in roster:
        path = Path(root) / p["profile_path"]
        played = sum(1 for m in matches if data.player_rows(m, p["steamids"]))
        msg = check_text(path.name, path.read_text(encoding="utf-8"), played, total)
        if msg:
            out.append(msg)
    team = Path(root) / "profiles" / "team-mod.md"
    msg = check_text(team.name, team.read_text(encoding="utf-8"), total, total)
    if msg:
        out.append(msg)
    return out
