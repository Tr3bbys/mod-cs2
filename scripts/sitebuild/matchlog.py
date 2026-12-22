"""A player's own match log notes (from his profile's "Match log" table), in plain English.

The log is written in shorthand while reviewing; this turns it into words for the site and
lines each row up with the game it belongs to by map and score, in order."""
from __future__ import annotations

import re


def _ordinal(n: int) -> str:
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"

KILLS = {"2": "two-kill", "3": "three-kill", "4": "four-kill", "5": "five-kill"}


def rows(profile_md: str) -> list[tuple[str, str, str]]:
    """(map, score like '13-11', notes) for each log row, oldest first."""
    m = re.search(r"^## Match log\s*\n(.*?)(?=^## |\Z)", profile_md, flags=re.M | re.S)
    if not m:
        return []
    out = []
    for line in m.group(1).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6 or not re.match(r"\d{4}-\d{2}-\d{2}", cells[0]):
            continue
        score = re.match(r"(\d+-\d+)", cells[2])
        out.append((cells[1].lower(), score.group(1) if score else "", " | ".join(cells[5:])))
    return out


def _plural(n: str, word: str) -> str:
    return f"{n} {word}{'' if n == '1' else 's'}"


def plain(note: str) -> str:
    """Shorthand to plain English."""
    s = note
    s = re.sub(r"\b(\d+)x (\d)k\b", lambda m: _plural(m.group(1), f"{KILLS.get(m.group(2), m.group(2) + '-kill')} round"), s)
    s = re.sub(r"\b(\d+)-(\d+) openings\b", r"opening duels \1 won, \2 lost", s)
    s = re.sub(r"\b(\d+) (enemy|enemies) / (\d+) team flashed\b",
               lambda m: f"flashed {_plural(m.group(1), 'enemy').replace('enemys', 'enemies')} and "
                         f"{_plural(m.group(3), 'teammate')}", s)
    s = re.sub(r"\bT ([\d.]+) / CT ([\d.]+) ADR\b", r"ADR \1 on T, \2 on CT", s)
    s = re.sub(r"\bADR rank (\d+)/(\d+)\b", r"ADR rank \1 of \2", s)
    s = re.sub(r"\b(T|CT) ([\d.]+) ADR\b", r"ADR \2 on \1", s)
    s = re.sub(r"\b(\d+)s\b", r"\1 seconds", s)
    s = re.sub(r"\((\d+)/10(, )?", lambda m: f"({_ordinal(11 - int(m.group(1)))} of 10 in the server{m.group(2) or ''}", s)
    s = re.sub(r"\b(\d+)/(\d+)\b", r"\1 of \2", s)
    s = re.sub(r"\bMOTM\b", "man of the match", s)
    s = re.sub(r"\bmulti-kills: ", "", s)
    s = s.replace("; ", ", ").replace(" | ", ", ")
    return s[:1].upper() + s[1:]


def notes_for(games: list[tuple[str, str]], profile_md: str) -> list[str]:
    """One plain note per game (map label lower case, score 'a-b'), matched in order; '' if none."""
    log = rows(profile_md)
    out, j = [], 0
    for mp, score in games:
        k = j
        while k < len(log) and (log[k][0] != mp or log[k][1] != score):
            k += 1
        if k < len(log):
            out.append(plain(log[k][2]))
            j = k + 1
        else:
            out.append("")
    return out
