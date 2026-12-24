"""MOD's chance of winning a game going in, from the gap between the two teams' average
Premier (Treb, 24 Dec 2026).

Valve doesn't publish how Premier points turn into win chances, so this is learned from MOD's
own games: a smooth curve (logistic) through every game where both sides had rated players,
win 1, draw a half, loss 0. Each game's figure is learned from MOD's OTHER games only, so it is
a genuine before-the-game guess that never knows its own result.
"""
import math

from sitebuild import insights

# A game's figure needs at least this many other rated games to learn from (the site's sample minimum).
MIN_GAMES = 20
# A win at this chance or lower is an upset; a loss at 100 minus this or higher is a shock loss.
UPSET_MAX = 35
# A gentle pull towards "no effect", so a handful of odd results can't bend the curve wildly.
RIDGE = 0.1


def _point(m) -> tuple[float, float] | None:
    """(Premier gap in thousands, opponents minus MOD; result 1, 0.5 or 0), or None if unrated."""
    lob = insights.lobby_strength(m)
    if not lob or not lob["mod"] or not lob["opp"]:
        return None
    res = m.summary["score"]["result"]
    return (lob["opp"] - lob["mod"]) / 1000, 1.0 if res == "win" else 0.0 if res == "loss" else 0.5


def fit(matches) -> tuple[float, float]:
    """Fit chance = 1 / (1 + e^-(a + b * gap in thousands)) to the rated games given."""
    pts = [p for p in map(_point, matches) if p]
    a = b = 0.0
    for _ in range(50):   # Newton's method; settles in a few steps
        ga, gb = -RIDGE * a, -RIDGE * b
        haa, hab, hbb = RIDGE, 0.0, RIDGE
        for x, y in pts:
            p = 1 / (1 + math.exp(-(a + b * x)))
            w = p * (1 - p)
            ga += y - p
            gb += (y - p) * x
            haa += w
            hab += w * x
            hbb += w * x * x
        det = haa * hbb - hab * hab
        a += (hbb * ga - hab * gb) / det
        b += (haa * gb - hab * ga) / det
    return a, b


def chance(model: tuple[float, float], gap: int) -> float:
    """MOD's chance of winning, 0 to 1, when the opponents' average is `gap` points higher."""
    a, b = model
    return 1 / (1 + math.exp(-(a + b * gap / 1000)))


def predictions(matches) -> dict:
    """{match id: {"pct", "games", "tag"}} for every rated game with enough other rated games.
    tag is "Upset", "Shock loss" or None."""
    rated = [m for m in matches if _point(m)]
    out = {}
    for m in rated:
        others = [x for x in rated if x is not m]
        if len(others) < MIN_GAMES:
            continue
        lob = insights.lobby_strength(m)
        pct = round(100 * chance(fit(others), lob["opp"] - lob["mod"]))
        res = m.summary["score"]["result"]
        tag = ("Upset" if res == "win" and pct <= UPSET_MAX else
               "Shock loss" if res == "loss" and pct >= 100 - UPSET_MAX else None)
        out[m.match_id] = {"pct": pct, "games": len(others), "tag": tag}
    return out
