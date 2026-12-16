"""Turn matches, roster and markdown into full HTML pages. All text passes through escape or scrub."""

import re
from html import escape
from pathlib import Path

import markdown as md_lib

from . import charts, insights, reportcard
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
    links = [f'<a href="{base}index.html">Home</a>', f'<a href="{base}plan.html">Team plan</a>',
             f'<a href="{base}whatsnew.html">What\'s new</a>']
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


RATING_NOTE = ("Rating 1.0 is HLTV's published formula (kills, survival and multi-kill rounds "
               "per round); about 1.00 is average. Placing is where that rating finished among "
               "everyone in the server: 10/10 best, 1/10 worst. It doesn't count damage, utility "
               "or trades, so read it next to ADR and KAST.")


def rating_explainer(example: tuple[str, str, dict] | None = None, open_: bool = False) -> str:
    """How Rating 1.0 and server placing are worked out, with a worked example from a
    real game: (player name, game label, scoreboard row)."""
    parts = [
        "<p><b>Rating 1.0</b> is HLTV's published formula. It scores a player on three things, "
        "each compared with an average player, so <b>1.00 is average</b>, above 1.00 is better "
        "than average and below is worse.</p>",
        "<ul>"
        "<li><b>Kills:</b> kills per round, divided by 0.679 (the average kills per round).</li>"
        "<li><b>Survival:</b> share of rounds you were alive at the end, divided by 0.317 "
        "(the average). This part counts at 0.7 weight.</li>"
        "<li><b>Multi-kills:</b> points per round, divided by 1.277 (the average). A round with "
        "1 kill scores 1 point, 2 kills 4, 3 kills 9, 4 kills 16, an ace 25, so big rounds count "
        "for a lot more.</li>"
        "</ul>",
        "<p><b>Rating = (Kills + 0.7 &times; Survival + Multi-kills) &divide; 2.7</b></p>",
        "<p>A player's overall rating comes from his totals across all his games, "
        "not an average of the game ratings.</p>",
        "<p><b>Server placing (1 to 10):</b> in each game, all 10 players in the server (both "
        "teams) are ranked by their rating for that game. Best = 10, worst = 1. The average "
        "placing is the average of those scores across a player's games. 5.5 is the middle.</p>",
        "<p><b>What it doesn't count:</b> damage, assists, flashes and other utility, trades, "
        "the bomb, or how much a kill mattered. A support player who flashes, holds a site and "
        "survives can be worth more than his rating shows, so read it next to ADR and KAST.</p>",
    ]
    if example:
        name, label, row = example
        rp = insights.rating_parts(row)
        if rp:
            n1, n2, n3, n4, n5 = rp["counts"]
            r = rp["rounds"]
            parts.append(
                f"<p><b>Worked example: {escape(name)}, {escape(label)}.</b> "
                f"{rp['kills']} kills in {r} rounds: {rp['kills']} &divide; {r} &divide; 0.679 = "
                f"{rp['kill']:.2f}. Alive at the end of {rp['survived']} of {r} rounds: "
                f"{rp['survived']} &divide; {r} &divide; 0.317 = {rp['survival']:.2f}. "
                f"Multi-kill points {rp['points']} ({n1}&times;1 + {n2}&times;4 + {n3}&times;9 + "
                f"{n4}&times;16 + {n5}&times;25): {rp['points']} &divide; {r} &divide; 1.277 = "
                f"{rp['multi']:.2f}. Rating = ({rp['kill']:.2f} + 0.7 &times; {rp['survival']:.2f} "
                f"+ {rp['multi']:.2f}) &divide; 2.7 = <b>{rp['rating']:.2f}</b>.</p>")
    attr = " open" if open_ else ""
    return (f'<details class="explainer"{attr}><summary>How the rating and placing work</summary>'
            + "".join(parts) + "</details>")


def _best_mod_row(match: Match, sids: dict) -> tuple[str, dict] | None:
    rows = [p for p in match.summary["scoreboard"]["my_team"] if p["steamid"] in sids]
    rows = [p for p in rows if insights.rating1(p) is not None]
    if not rows:
        return None
    best = max(rows, key=insights.rating1)
    return sids[best["steamid"]], best


def _game_label(match: Match) -> str:
    sc = match.summary["score"]
    res = "W" if sc["result"] == "win" else "L"
    return f'{match.map.replace("de_", "").capitalize()} {sc["my_team"]}-{sc["opponents"]} {res}'


def _match_example(match: Match, sids: dict):
    best = _best_mod_row(match, sids)
    return (best[0], _game_label(match) + " (MOD's top rating this game)", best[1]) if best else None


def _home_explainer(matches: list[Match], roster: list[dict]) -> str:
    if not matches:
        return rating_explainer(open_=True)
    sids = roster_sid_names(roster)
    best = _best_mod_row(matches[-1], sids)
    ex = (best[0], _game_label(matches[-1]) + " (the latest game, MOD's top rating)", best[1]) if best else None
    return rating_explainer(ex, open_=True)


CARD_NOTE = ("How the report card works: each stat is ranked against every player in the same "
             "server (both teams) and scored 1 to 10, the same way as the server placing (10 = best "
             "in the game). An area's score is the average of its stats. 7 or more = Strong, "
             "4 or less = Work on, in between = Average. The overall card averages his games. "
             "Discipline compares with MOD's side only, because the demos give that detail for "
             "our side but not for the opponents. Positioning isn't graded: the demos only give "
             "area names, not angles.")

_AREA_METRICS = {a: [m[0] for m in ms] for a, _n, ms in reportcard.LOBBY_AREAS + reportcard.SIDE_AREAS}


def _grade(score: float) -> str:
    v = reportcard.verdict(score)
    cls = {"Strong": "strong", "Average": "avg", "Work on": "weak"}[v]
    return f'<span class="grade {cls}">{score:.1f}/10 &middot; {v}</span>'


def _best_worst_line(card: dict) -> str:
    best, worst = reportcard.strengths_and_work_ons(card)
    if not best:
        return ""
    return (f'<p class="cardline"><b>Best areas:</b> {escape(", ".join(best))}. '
            f'<b>Weakest areas:</b> {escape(", ".join(worst))}.</p>')


def _match_card_table(card: dict) -> str:
    rows = []
    for area in reportcard.AREA_NAMES:
        if area not in card:
            continue
        v = card[area]
        detail = "<br>".join(f"{escape(lab)}: <b>{escape(val)}</b> (avg {escape(avg)})"
                             for lab, val, avg in v["metrics"])
        rows.append([escape(area), _grade(v["score"]), detail])
    return _table(["Area", "Score", "His numbers vs the average"], rows, "card")


def _career_card_html(matches: list[Match], ids, name: str) -> str:
    card = reportcard.career_card(matches, ids)
    if not card:
        return ""
    rows = [[escape(a), _grade(card[a]["score"]), escape("; ".join(_AREA_METRICS[a])), card[a]["games"]]
            for a in reportcard.AREA_NAMES if a in card]
    html_ = ("<section><h2>Report card</h2>" + _best_worst_line(card)
             + _table(["Area", "Score (all games)", "Made up of", "Games"], rows, "card"))
    own = [m for m in matches if reportcard.match_card(m, ids)]
    if own:
        last = own[-1]
        lc = reportcard.match_card(last, ids)
        html_ += (f"<details><summary>Latest game: {escape(_game_label(last))}</summary>"
                  + _best_worst_line(lc) + _match_card_table(lc) + "</details>")
    return html_ + f'<p class="legend">{escape(CARD_NOTE)}</p></section>'


def _match_cards_html(match: Match, roster: list[dict]) -> str:
    parts = []
    for p in roster:
        card = reportcard.match_card(match, p.get("steamids", [p["steamid"]]))
        if not card:
            continue
        best, worst = reportcard.strengths_and_work_ons(card)
        summary = escape(p["name"])
        if best:
            summary += escape(f": best {', '.join(best)}; weakest {', '.join(worst)}")
        parts.append(f"<details><summary>{summary}</summary>{_match_card_table(card)}</details>")
    if not parts:
        return ""
    return ("<section><h2>Report cards</h2>" + "".join(parts)
            + f'<p class="legend">{escape(CARD_NOTE)}</p></section>')


def _pct(rec) -> str:
    won, n = rec
    return f"{round(100 * won / n)}% ({won} of {n})" if n else "–"


def _team_stats_rows(matches: list[Match], notes: dict) -> list[list]:
    """Rows of (measure, value) for the team stats table, from the given matches."""
    op = insights.opening_record(matches)
    rows = [["Round wins after MOD's first kill", _pct(op["first_kill"])],
            ["Round wins after MOD's first death", _pct(op["first_death"])]]
    for k, v in insights.buy_record(matches).items():
        if v[1]:
            rows.append([escape(k), _pct(v)])
    bomb = insights.bomb_record(matches)
    if bomb:
        rows.append(["Post-plant (MOD planted on T)", _pct(bomb["post_plant"])])
        rows.append(["Retakes (enemy planted, MOD on CT)", _pct(bomb["retake"])])
    return rows


def _caller_table(matches: list[Match], notes: dict) -> str:
    rec = insights.caller_record(matches, notes)
    if not rec:
        return "<p>No callers recorded yet.</p>"
    rows = [[escape(c), f'{v["matches"][0]}-{v["matches"][1] - v["matches"][0]}', _pct(v["rounds"])]
            for c, v in sorted(rec.items())]
    return (_table(["Caller", "Matches W-L", "Rounds won"], rows)
            + '<p class="legend">Only matches where the caller was recorded.</p>')


def render_home(matches: list[Match], roster: list[dict], team_md: str,
                notes: dict | None = None) -> str:
    notes = notes or {}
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
        + "</section><section><h2>Team stats</h2><p>Every match, counted from the demos.</p>"
        + _table(["Measure", "Rounds won"], _team_stats_rows(matches, notes))
        + "<h2>By caller</h2>" + _caller_table(matches, notes)
        + '</section><section id="rating">'
        + _home_explainer(matches, roster)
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
    ids = player.get("steamids", [player["steamid"]])
    t = player_totals(matches, ids)
    kd = round(t["kills"] / t["deaths"], 2) if t["deaths"] else None
    placings = [pl for m in matches for sid, pl in insights.server_placings(m).items() if sid in ids]
    career = insights.career_rating(matches, ids)
    avg_place = round(sum(pl["score"] for pl in placings) / len(placings), 1) if placings else None
    totals = _table(
        ["Matches", "Rounds", "K / D / A", "K/D", "ADR", "KAST", "Rating 1.0", "Server placing (avg)",
         "HS", "Opening duels W-L", "Trade kills", "Deaths traded"],
        [[t["matches"], t["rounds"], f'{t["kills"]} / {t["deaths"]} / {t["assists"]}', _fmt(kd),
          _fmt(t["adr"]), _fmt(t["kast_pct"], "%"),
          _fmt(round(career, 2) if career is not None else None),
          _fmt(avg_place, "/10"), _fmt(t["hs_pct"], "%"),
          f'{t["opening_wins"]}-{t["opening_losses"]}', t["trade_kills"], t["traded_deaths"]]])
    totals += f'<p class="legend">{escape(RATING_NOTE)}</p>'
    own = [m for m in matches if player_rows(m, ids)]
    if own:
        row = next(p for p in own[-1].summary["scoreboard"]["my_team"] if p["steamid"] in ids)
        totals += rating_explainer((player["name"], _game_label(own[-1]) + " (his latest game)", row))
    po = insights.player_opening_record(matches, ids)
    wl = insights.won_lost_damage(matches, ids)
    ue = insights.untraded_early_deaths(matches, ids)
    matters = _table(["Measure", "Value"], [
        ["Rounds won when he won the opening duel", _pct(po["won"])],
        ["Rounds won when he lost the opening duel", _pct(po["lost"])],
        ["Damage per round in rounds MOD won", f'{_fmt(wl["won"])} ({wl["won_rounds"]} rounds)'],
        ["Damage per round in rounds MOD lost", f'{_fmt(wl["lost"])} ({wl["lost_rounds"]} rounds)'],
        ["Untraded deaths in the first 30 seconds",
         f'{ue["count"]} of {ue["deaths"]} deaths ({round(100 * ue["count"] / ue["deaths"]) if ue["deaths"] else 0}%)'],
    ])
    pos = insights.positions(matches, ids)
    pos_html = ""
    if pos:
        prow = []
        for mp, sides in sorted(pos.items()):
            for side, d in sorted(sides.items()):
                fmt = lambda items: escape(", ".join(f"{n} ({c})" for n, c in items[:4])) or "–"
                prow.append([escape(map_label(mp)), side, fmt(d["setup"]), fmt(d["deaths"])])
        pos_html = ("<section><h2>Positions</h2><p>From demos parsed since 2026-12-16. Spot = where he "
                    "was 20 seconds into the round, in the game's own callout names; counts in brackets.</p>"
                    + _table(["Map", "Side", "Spot at 20s", "Died at"], prow) + "</section>")
    adr_pts, kast_pts, place_pts, log_rows = [], [], [], []
    for i, m in enumerate(matches, 1):
        d = player_rows(m, ids)
        if d is None:
            continue
        short = map_label(m.map)
        adr_pts.append((short, d["adr"]))
        kast_pts.append((short, d["kast_pct"]))
        pl = insights.server_placings(m).get(d["steamid"])
        place_pts.append((short, pl["score"] if pl else None))
        s = m.summary["score"]
        log_rows.append([
            f'<a href="../matches/{m.match_id}.html">Match {i}: {escape(short)}</a>',
            f'{s["my_team"]}-{s["opponents"]} {_result_badge(m)}',
            f'{d["kills"]}-{d["deaths"]}', _fmt(d["adr"]), _fmt(d["kast_pct"], "%"),
            _fmt(pl["rating"] if pl else None), f'{pl["score"]}/10' if pl else "–"])
    body = (
        f'<h1>{escape(player["name"])}</h1><section>{totals}</section>'
        '<section class="charts"><div><h2>ADR by match</h2>'
        + charts.trend_chart(adr_pts, f'{player["name"]} ADR', color=charts.T_GOLD)
        + "</div><div><h2>KAST % by match</h2>"
        + charts.trend_chart(kast_pts, f'{player["name"]} KAST %', y_max=100)
        + "</div><div><h2>Server placing by match (out of 10)</h2>"
        + charts.trend_chart(place_pts, f'{player["name"]} server placing', y_max=10)
        + '</div></section>'
        + _career_card_html(matches, ids, player["name"])
        + "<section><h2>When it matters</h2>" + matters + "</section>" + pos_html
        + '<section class="prose">'
        + render_markdown(_cross_match_scrub(profile_md, matches, roster))
        + "</section><section><h2>Matches</h2>"
        + _table(["Match", "Score", "K-D", "ADR", "KAST", "Rating 1.0", "Placing"], log_rows)
        + "</section>"
    )
    return _shell(player["name"], body, roster, "../")


def _scoreboard(m: Match, side: str, sids: set[str]) -> str:
    placings = insights.server_placings(m)
    rows = []
    for p in m.summary["scoreboard"][side]:
        pl = placings.get(p["steamid"])
        rows.append([escape(display_name(m, p, sids)), p["kills"], p["deaths"], p["assists"],
                     _fmt(p["adr"]), _fmt(p["kast_pct"], "%"),
                     f'{p["opening_wins"]}-{p["opening_losses"]}',
                     _fmt(pl["rating"] if pl else None), f'{pl["score"]}/10' if pl else "–"])
    return _table(["Player", "K", "D", "A", "ADR", "KAST", "Opening W-L", "Rating 1.0", "Placing"],
                  rows, "score")


def _round_table(m: Match, rounds: list[dict], names: dict[str, str]) -> str:
    has_places = any(r.get("place_20s") or r.get("death_place") for r in rounds)
    rows = []
    for r in rounds:
        killer = r.get("killed_by")
        killer = names.get(killer, "self or world" if killer == "self/world" else "unknown") if killer else ""
        rows.append([r["round"], r["side"], "won" if r["won"] else "lost",
                     escape(f'{r["team_buy"]} vs {r["enemy_buy"]}'), r["kills"], r["damage"],
                     escape(killer) if r["died"] else "survived",
                     escape(r["opening_duel"] or ""), "yes" if r["kast"] else "no"])
        if has_places:
            rows[-1] += [escape(r.get("place_20s") or ""), escape(r.get("death_place") or "")]
    head = ["Round", "Side", "Result", "Buy", "Kills", "Damage", "Died to", "Opening", "KAST"]
    return _table(head + (["Spot at 20s", "Died at"] if has_places else []), rows, "rounds")


def render_match(match: Match, roster: list[dict], review_md: str | None,
                 number: int | None = None, other_opponents: set[str] | None = None,
                 other_stand_ins: set[str] | None = None, notes: dict | None = None) -> str:
    notes = notes or {}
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
    caller = (notes.get(match.match_id) or {}).get("caller")
    head += f"<p>Caller: {escape(caller) if caller else 'not recorded'}.</p>"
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
        + "<h2>Opponents</h2>" + _scoreboard(match, "opponents", sids)
        + f'<p class="legend">{escape(RATING_NOTE)}</p>'
        + rating_explainer(_match_example(match, sids)) + '</section>'
        + "<section><h2>Team stats this match</h2>"
        + _table(["Measure", "Rounds won"], _team_stats_rows([match], notes)) + "</section>"
        + _match_cards_html(match, roster)
        + f"<section><h2>Round by round</h2>{details}</section>"
        + f'<section class="prose review">{review}</section>'
    )
    return _shell(title, body, roster, "../")


# Sections of the plan kept off the public page: questions meant for one
# player at a time, and the internal change log.
_PLAN_PRIVATE_SECTIONS = ("Open questions", "Change log")


def render_changelog(changelog_md: str, matches: list[Match], roster: list[dict]) -> str:
    """Patch notes for the team: what changed on the site and why."""
    body = '<section class="prose">' + render_markdown(_cross_match_scrub(changelog_md, matches, roster)) + "</section>"
    return _shell("What's new", body, roster, "")


def render_plan(plan_md: str, matches: list[Match], roster: list[dict]) -> str:
    """The locked team plan: roles, round structure, map setups and trial measures."""
    sections = re.split(r"\n(?=## )", plan_md)
    kept = [s for s in sections
            if not any(s.startswith(f"## {name}") for name in _PLAN_PRIVATE_SECTIONS)]
    paras = re.split(r"\n\s*\n", "\n".join(kept))
    text = "\n\n".join(p for p in paras if not p.strip().startswith("Agreed by"))
    body = '<section class="prose plan">' + render_markdown(_cross_match_scrub(text, matches, roster)) + "</section>"
    return _shell("Team plan", body, roster, "")
