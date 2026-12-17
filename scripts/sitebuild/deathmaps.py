"""Death maps: where a player died, plotted on each map's radar.

Positions come from the compact game copies (reports/gamedata/*/event_player_death.parquet).
The radar calibration (maps/calibration.json) comes from CS2's own overview files via awpy,
never guessed: pixel = (x - pos_x) / scale, (pos_y - y) / scale on a 1024 radar.
"""
from __future__ import annotations

import json
from html import escape
from pathlib import Path

from .data import Match

MAPS_DIR = Path(__file__).resolve().parent / "maps"
T_COLOUR, CT_COLOUR = "#E0A23A", "#4C9BFF"
MAP_NAMES = {"de_ancient": "Ancient", "de_anubis": "Anubis", "de_cache": "Cache", "de_dust2": "Dust2",
             "de_inferno": "Inferno", "de_mirage": "Mirage", "de_nuke": "Nuke"}


def _calibration() -> dict:
    path = MAPS_DIR / "calibration.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _death_table(match: Match):
    stem = match.stats_path.name.replace("_stats.json", "")
    path = match.stats_path.parent / "gamedata" / stem / "event_player_death.parquet"
    if not path.exists():
        return None
    import pandas as pd
    return pd.read_parquet(path, columns=["user_steamid", "user_team_num", "user_X", "user_Y", "user_Z"])


def deaths(matches: list[Match], steamids) -> tuple[dict, int]:
    """({map: [(side, x, y, z)]}, games used) for every game with a saved copy."""
    ids = {str(s) for s in steamids}
    out: dict[str, list] = {}
    games = 0
    for m in matches:
        df = _death_table(m)
        if df is None:
            continue
        mine = df[df["user_steamid"].astype(str).isin(ids)]
        if mine.empty:
            continue
        games += 1
        for r in mine.itertuples(index=False):
            side = "CT" if r.user_team_num == 3 else "T"
            out.setdefault(m.map, []).append((side, float(r.user_X), float(r.user_Y), float(r.user_Z)))
    return out, games


def _svg(img: str, points: list, cal: dict, label: str) -> str:
    dots = []
    for side, x, y, _z in points:
        px, py = (x - cal["pos_x"]) / cal["scale"], (cal["pos_y"] - y) / cal["scale"]
        if not (0 <= px <= 1024 and 0 <= py <= 1024):
            continue
        colour = CT_COLOUR if side == "CT" else T_COLOUR
        dots.append(f'<circle cx="{px:.0f}" cy="{py:.0f}" r="13" fill="{colour}" '
                    f'fill-opacity="0.8" stroke="#070B0F" stroke-width="3"/>')
    return (f'<figure class="deathmap"><svg viewBox="0 0 1024 1024" role="img" aria-label="{escape(label)}">'
            f'<image href="{img}" width="1024" height="1024"/>{"".join(dots)}</svg>'
            f"<figcaption>{escape(label)}</figcaption></figure>")


def deathmaps_html(matches: list[Match], steamids, name: str, base: str) -> str:
    cal_all = _calibration()
    by_map, games = deaths(matches, steamids)
    figs = []
    for mp in sorted(by_map, key=lambda k: -len(by_map[k])):
        cal = cal_all.get(mp)
        if not cal or not (MAPS_DIR / f"{mp}.png").exists():
            continue
        pts = by_map[mp]
        nice = MAP_NAMES.get(mp, mp)
        t, ct = sum(p[0] == "T" for p in pts), sum(p[0] == "CT" for p in pts)
        low = cal.get("lower_below_z")
        if low is not None and (MAPS_DIR / f"{mp}_lower.png").exists():
            upper = [p for p in pts if p[3] >= low]
            lower = [p for p in pts if p[3] < low]
            figs.append(_svg(f"{base}assets/maps/{mp}.png", upper, cal,
                             f"{nice} upper level: {len(upper)} deaths"))
            if lower:
                figs.append(_svg(f"{base}assets/maps/{mp}_lower.png", lower, cal,
                                 f"{nice} lower level: {len(lower)} deaths"))
        else:
            figs.append(_svg(f"{base}assets/maps/{mp}.png", pts, cal,
                             f"{nice}: {len(pts)} deaths ({t} on T, {ct} on CT)"))
    if not figs:
        return ""
    return ('<section><h2>Where he dies</h2>'
            f'<p>Every death of {escape(name)}\'s in the {games} games where we kept a full copy of the game. '
            '<span class="dot t"></span> Gold dots are deaths on T, <span class="dot ct"></span> blue on CT. '
            "Look for clusters: a spot where he dies again and again is worth a change of angle or timing.</p>"
            f'<div class="deathgrid">{"".join(figs)}</div></section>')
