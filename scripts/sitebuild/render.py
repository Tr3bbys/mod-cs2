"""Turn matches, roster and markdown into full HTML pages. All text passes through escape or scrub."""

import re
from html import escape
from pathlib import Path

import markdown as md_lib

from . import charts
from .data import Match, motm, player_rows, player_totals, roster_sid_names, team_record
from .privacy import (all_opponent_names, all_stand_in_names, display_name, opponent_map,
                      scrub_text, stand_in_map)

MAPS_DIR = Path(__file__).resolve().parent / "maps"
_PRIVATE_PARA = re.compile(r"^(Identity:|This file is the long-term picture)|team\.json|`reports/`")


def map_label(map_name: str) -> str:
    return map_name.removeprefix("de_").replace("_", " ").title()


def match_date_label(m: Match) -> str:
    return f"{map_label(m.map)} {m.summary['score']['my_team']}-{m.summary['score']['opponents']}"


def render_markdown(md: str) -> str:
    # Python-Markdown needs a blank line before a list that follows a text line.
    md = re.sub(r"(?m)^(?![ \t]*([-*]|\d+\.) )([^\n|#]+)\n(?=[-*] )", r"\2\n\n", md)
    out = md_lib.markdown(md, extensions=["tables"])
    # Wide tables scroll inside their own box instead of widening the page on phones.
    return out.replace("<table>", '<div class="tablewrap"><table>').replace("</table>", "</table></div>")


def clean_profile(md: str) -> str:
    """Drop paragraphs that hold SteamIDs or local file notes, and the private-audience phrase."""
    paras = re.split(r"\n\s*\n", md)
    kept = [p for p in paras if not _PRIVATE_PARA.search(p.strip())]
    text = "\n\n".join(kept)
    return re.sub(r" \(for \w+ to pass on[^)]*\)", "", text)


def _cross_match_scrub(md: str, matches: list[Match], roster: list[dict]) -> str:
    sids = roster_sid_names(roster)
    reps = {n: "a stand-in" for n in all_stand_in_names(matches, sids)}
    reps.update({n: "an opponent" for n in all_opponent_names(matches)})
    return scrub_text(clean_profile(md), reps)


def _available_maps() -> set[str]:
    return {p.stem for p in MAPS_DIR.glob("*.png")} if MAPS_DIR.exists() else set()


def _shell(title: str, body: str, roster: list[dict], base: str) -> str:
    links = [f'<a href="{base}index.html">Home</a>', f'<a href="{base}plan.html">Team plan</a>']
    links += [f'<a href="{base}players/{p["slug"]}.html">{escape(p["name"])}</a>' for p in roster]
    links.append(f'<a href="{base}index.html#matches">Matches</a>')
    return (
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)} | MOD</title>"
        f'<link rel="stylesheet" href="{base}assets/style.css"></head><body>'
        f'<header><a class="brand" href="{base}index.html">MOD</a>'
        f'<nav>{"".join(links)}</nav></header>'
        f"<main>{body}</main>"
        "<footer>Numbers come from the match demos. Opponents are shown as Opponent 1 to 5.</footer>"
        "</body></html>\n"
    )


def _table(headers: list[str], rows: list[list], cls: str = "") -> str:
    head = "".join(f"<th>{escape(str(h))}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return (f'<div class="tablewrap"><table class="{cls}"><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


def _fmt(v, suffix: str = "") -> str:
    return "–" if v is None else escape(f"{v}{suffix}")


def _map_visual(map_name: str, cls: str, base: str, maps: set[str]) -> str:
    if map_name in maps:
        return (f'<img class="{cls}" src="{base}assets/maps/{escape(map_name)}.png" '
                f'alt="{escape(map_label(map_name))} overview" loading="lazy">')
    return f'<div class="{cls} banner">{escape(map_label(map_name))}</div>'


def _result_badge(m: Match) -> str:
    won = m.summary["score"]["result"] == "win"
    return f'<span class="badge {"win" if won else "loss"}">{"W" if won else "L"}</span>'


MOTM_RULE = ("Man of the match: the MOD player with the best combined rank for ADR "
             "and KAST (K/D breaks a tie). Stand-ins can't win.")


def _motm_text(m: Match, roster_sids) -> str:
    p = motm(m, roster_sids)
    if p is None:
        return "-"
    return (f'{escape(display_name(m, p, roster_sids))} '
            f'({_fmt(p["adr"])} ADR, {_fmt(p["kast_pct"], "%")} KAST)')


def render_home(matches: list[Match], roster: list[dict], team_md: str) -> str:
    sids = roster_sid_names(roster)
    maps = _available_maps()
    rec = team_record(matches)
    map_rows = [[escape(map_label(k)), v[0], v[1]] for k, v in sorted(rec["by_map"].items())]
    match_rows = []
    for i, m in reversed(list(enumerate(matches, 1))):
        s = m.summary["score"]
        match_rows.append([
            _map_visual(m.map, "thumb", "", maps),
            f'<a href="matches/{m.match_id}.html">Match {i}: {escape(map_label(m.map))}</a>',
            f'{s["my_team"]}-{s["opponents"]} {_result_badge(m)}',
            _motm_text(m, sids),
        ])
    players = "".join(
        f'<li><a href="players/{p["slug"]}.html">{escape(p["name"])}</a></li>' for p in roster)
    body = (
        "<h1>MOD match reviews</h1>"
        f'<section class="tiles"><div class="tile"><span class="big">{rec["wins"]}-{rec["losses"]}</span>'
        f'<span>Record ({len(matches)} matches)</span></div></section>'
        f'<section><h2>Players</h2><ul class="players">{players}</ul></section>'
        "<section><h2>Record by map</h2>"
        + _table(["Map", "Won", "Lost"], map_rows)
        + '</section><section class="prose">'
        + render_markdown(_cross_match_scrub(team_md, matches, roster))
        + '</section><section id="matches"><h2>Matches (newest first)</h2>'
        + _table(["", "Match", "Score", "MOTM"], match_rows, "matches")
        + f'<p class="legend">{escape(MOTM_RULE)}</p>'
        + "</section>"
    )
    return _shell("Home", body, roster, "")


def render_player(player: dict, matches: list[Match], profile_md: str,
                  roster: list[dict] | None = None) -> str:
    roster = roster or [player]
    t = player_totals(matches, player.get("steamids", player["steamid"]))
    kd = round(t["kills"] / t["deaths"], 2) if t["deaths"] else None
    totals = _table(
        ["Matches", "Rounds", "K / D / A", "K/D", "ADR", "KAST", "HS", "Opening duels W-L",
         "Trade kills", "Deaths traded"],
        [[t["matches"], t["rounds"], f'{t["kills"]} / {t["deaths"]} / {t["assists"]}', _fmt(kd),
          _fmt(t["adr"]), _fmt(t["kast_pct"], "%"), _fmt(t["hs_pct"], "%"),
          f'{t["opening_wins"]}-{t["opening_losses"]}', t["trade_kills"], t["traded_deaths"]]])
    adr_pts, kast_pts, log_rows = [], [], []
    for i, m in enumerate(matches, 1):
        d = player_rows(m, player.get("steamids", player["steamid"]))
        if d is None:
            continue
        short = map_label(m.map)
        adr_pts.append((short, d["adr"]))
        kast_pts.append((short, d["kast_pct"]))
        s = m.summary["score"]
        log_rows.append([
            f'<a href="../matches/{m.match_id}.html">Match {i}: {escape(short)}</a>',
            f'{s["my_team"]}-{s["opponents"]} {_result_badge(m)}',
            f'{d["kills"]}-{d["deaths"]}', _fmt(d["adr"]), _fmt(d["kast_pct"], "%")])
    body = (
        f'<h1>{escape(player["name"])}</h1><section>{totals}</section>'
        '<section class="charts"><div><h2>ADR by match</h2>'
        + charts.trend_chart(adr_pts, f'{player["name"]} ADR', color=charts.T_GOLD)
        + "</div><div><h2>KAST % by match</h2>"
        + charts.trend_chart(kast_pts, f'{player["name"]} KAST %', y_max=100)
        + '</div></section><section class="prose">'
        + render_markdown(_cross_match_scrub(profile_md, matches, roster))
        + "</section><section><h2>Matches</h2>"
        + _table(["Match", "Score", "K-D", "ADR", "KAST"], log_rows)
        + "</section>"
    )
    return _shell(player["name"], body, roster, "../")


def _scoreboard(m: Match, side: str, sids: set[str]) -> str:
    rows = []
    for p in m.summary["scoreboard"][side]:
        rows.append([escape(display_name(m, p, sids)), p["kills"], p["deaths"], p["assists"],
                     _fmt(p["adr"]), _fmt(p["kast_pct"], "%"),
                     f'{p["opening_wins"]}-{p["opening_losses"]}'])
    return _table(["Player", "K", "D", "A", "ADR", "KAST", "Opening W-L"], rows, "score")


def _round_table(m: Match, rounds: list[dict], names: dict[str, str]) -> str:
    rows = []
    for r in rounds:
        killer = r.get("killed_by")
        killer = names.get(killer, "self or world" if killer == "self/world" else "unknown") if killer else ""
        rows.append([r["round"], r["side"], "won" if r["won"] else "lost",
                     escape(f'{r["team_buy"]} vs {r["enemy_buy"]}'), r["kills"], r["damage"],
                     escape(killer) if r["died"] else "survived",
                     escape(r["opening_duel"] or ""), "yes" if r["kast"] else "no"])
    return _table(["Round", "Side", "Result", "Buy", "Kills", "Damage", "Died to", "Opening", "KAST"],
                  rows, "rounds")


def render_match(match: Match, roster: list[dict], review_md: str | None,
                 number: int | None = None, other_opponents: set[str] | None = None,
                 other_stand_ins: set[str] | None = None) -> str:
    s = match.summary
    sids = roster_sid_names(roster)
    opp = opponent_map(match)
    names = dict(opp)
    for p in s["scoreboard"]["my_team"]:
        names[p["name"]] = display_name(match, p, sids)
    sc, hs = s["score"], s["half_score"]
    title = f'{map_label(match.map)} {sc["my_team"]}-{sc["opponents"]}'
    head = (
        f'<section class="matchhead">{_map_visual(match.map, "mapimg", "../", _available_maps())}'
        f'<div><h1>{"Match " + str(number) + ": " if number else ""}{escape(title)} '
        f'{_result_badge(match)}</h1>'
        f'<p>MOD started on {escape(s["started_as"])}. Halves: '
        f'{hs["first_half"][0]}-{hs["first_half"][1]}, {hs["second_half"][0]}-{hs["second_half"][1]}.</p>'
    )
    head += (f'<p class="motm" title="{escape(MOTM_RULE)}">Man of the match: '
             f'<strong>{_motm_text(match, sids)}</strong></p>')
    if s.get("disconnects"):
        dc = ", ".join(f'{escape(names.get(d["player"], "a player"))} (round {d["round"]})'
                       for d in s["disconnects"])
        head += f"<p>Disconnects: {dc}.</p>"
    head += "</div></section>"
    tables = [(s["treb"]["name"], s["rounds"])]
    tables += [(d["name"], d["rounds"]) for d in s.get("teammates_detail", {}).values()]
    details = "".join(
        f'<details><summary>{escape(names.get(n, n))}: round by round</summary>'
        f"{_round_table(match, rows, names)}</details>" for n, rows in tables)
    # This match's opponents become Opponent N; any other match's opponent named in
    # the review (comparisons with earlier games) becomes "an opponent". Stand-ins
    # likewise, so a stand-in's name from another game (or an old name) is hidden too.
    replacements = {n: "a stand-in" for n in (other_stand_ins or set())}
    replacements.update({n: "an opponent" for n in (other_opponents or set())})
    replacements.update(stand_in_map(match, sids))
    replacements.update(opp)
    review = (render_markdown(scrub_text(review_md, replacements)) if review_md
              else "<p>Review not written yet.</p>")
    body = (
        head
        + "<section><h2>Rounds</h2>" + charts.round_strip(s["rounds"])
        + '<p class="legend">'
        + "".join(f'<span class="key"><span class="cell {c}"></span> {lab}</span>'
                  for c, lab in [("t won", "T won"), ("t lost", "T lost"),
                                 ("ct won", "CT won"), ("ct lost", "CT lost")])
        + '<span>Tap or hover a round for the buys.</span></p></section>'
        + "<section><h2>MOD</h2>" + _scoreboard(match, "my_team", sids)
        + "<h2>Opponents</h2>" + _scoreboard(match, "opponents", sids) + "</section>"
        + f"<section><h2>Round by round</h2>{details}</section>"
        + f'<section class="prose review">{review}</section>'
    )
    return _shell(title, body, roster, "../")


# Sections of the plan kept off the public page: questions meant for one
# player at a time, and the internal change log.
_PLAN_PRIVATE_SECTIONS = ("Open questions", "Change log")


def render_plan(plan_md: str, matches: list[Match], roster: list[dict]) -> str:
    """The locked team plan: roles, round structure, map setups and trial measures."""
    sections = re.split(r"\n(?=## )", plan_md)
    kept = [s for s in sections
            if not any(s.startswith(f"## {name}") for name in _PLAN_PRIVATE_SECTIONS)]
    paras = re.split(r"\n\s*\n", "\n".join(kept))
    text = "\n\n".join(p for p in paras if not p.strip().startswith("Agreed by"))
    body = '<section class="prose plan">' + render_markdown(_cross_match_scrub(text, matches, roster)) + "</section>"
    return _shell("Team plan", body, roster, "")
