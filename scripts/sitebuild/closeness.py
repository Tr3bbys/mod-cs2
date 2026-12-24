"""How competitive a game was, as 1 to 5 stars (Treb, 24 Dec 2026). From how the game played out
only, never anyone's rating, so it says how close it was, not who was expected to win.

Points:
  final margin   3 for a gap of up to about 2 rounds, 2 for up to 4, 1 for up to 6 (scaled to the
                 rounds needed to win, so shorter games to 9 work too)
  overtime       1
  back and forth 1 if the lead changed hands at least twice or the score was level at least 3 times
  never a rout   1 if neither side was ever more than about 4 rounds ahead
Stars are the points plus 1, up to 5."""
from __future__ import annotations

from .data import Match

REGULATION = 13   # rounds to win a full game; overtime games are scaled against this
STAR = "\u2605"


def closeness(m: Match) -> dict:
    s = m.summary
    a, b = s["score"]["my_team"], s["score"]["opponents"]
    overtime = a + b > 2 * (REGULATION - 1) and max(a, b) > REGULATION
    target = REGULATION if overtime else max(a, b, 1)
    us = them = lead = biggest = level = changes = 0
    for r in s.get("rounds") or []:
        if r["won"]:
            us += 1
        else:
            them += 1
        biggest = max(biggest, abs(us - them))
        if us == them:
            level += 1
        now = (us > them) - (us < them)
        if now and lead and now != lead:
            changes += 1
        if now:
            lead = now
    margin = abs(a - b)
    share = margin / target
    pts_margin = 3 if share <= 0.16 else 2 if share <= 0.31 else 1 if share <= 0.47 else 0
    swings = changes >= 2 or level >= 3
    tight = biggest / target <= 0.31
    points = pts_margin + overtime + swings + tight
    reasons = []
    if pts_margin:
        reasons.append(f"decided by {margin} round{'' if margin == 1 else 's'}")
    if overtime:
        reasons.append("went to overtime")
    if swings:
        reasons.append(f"the lead changed hands {changes} time{'' if changes == 1 else 's'} "
                       f"and the score was level {level} time{'' if level == 1 else 's'}")
    if tight:
        reasons.append(f"neither side was ever more than {biggest} round{'' if biggest == 1 else 's'} ahead")
    return {"stars": min(5, points + 1), "points": points, "margin": margin, "overtime": overtime,
            "target": target, "changes": changes, "level": level, "biggest": biggest, "reasons": reasons}


def stars_html(m: Match) -> str:
    c = closeness(m)
    n = c["stars"]
    return (f'<span class="stars" aria-label="{n} of 5 stars for how competitive it was" '
            f'title="How competitive: {n} of 5">' + STAR * n + "<i>" + STAR * (5 - n) + "</i></span>")


def note_html(m: Match) -> str:
    """One line for a match page: the stars and what earned them."""
    c = closeness(m)
    why = "; ".join(c["reasons"]) if c["reasons"] else f"one-sided: decided by {c['margin']} rounds"
    return (f'<p class="howclose">How competitive: {stars_html(m)} {why[0].upper() + why[1:]}.</p>')
