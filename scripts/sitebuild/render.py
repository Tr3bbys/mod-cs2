"""Turn matches, roster and markdown into full HTML pages. All text passes through escape or scrub."""

import hashlib
import json
import re
import zlib
from collections import Counter
from html import escape
from pathlib import Path

import markdown as md_lib

from . import newsbar
from . import blog, closeness, intro, winpredict, rolefire, pagehead, teamlock, octagon, themes, callertools, clips, clubhouse, deathmaps, playbook, charts, insights, matchlog, media, reportcard, roles
from .data import (Match, match_label, match_type, motm, player_games, player_rows, player_totals,
                   record_text, roster_sid_names, team_record)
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


MAPLOGO_DIR = Path(__file__).parent / "assets" / "maplogos"  # CS2's official map logos, from the game files


def _available_maps() -> set[str]:
    return {p.stem for p in MAPS_DIR.glob("*.png")} if MAPS_DIR.exists() else set()


# Changes whenever the stylesheet changes, so browsers fetch the new one instead of a cached copy.
CSS_VERSION = hashlib.md5((Path(__file__).parent / "style.css").read_bytes()).hexdigest()[:8]


ASSETS_DIR = Path(__file__).parent / "assets"


def _player_logo(slug: str, base: str, cls: str, small: bool = False) -> str:
    """The player's own badge, if one has been added to sitebuild/assets. Small badges are his team
    shirt (assets/shirts), the large one on his page is his logo."""
    if small and (ASSETS_DIR / "shirts" / f"{slug}-small.webp").exists():
        return f'<img src="{base}assets/shirts/{slug}-small.webp" alt="" class="{cls} shirtbadge pc-{slug}">'
    name = f"player-{slug}{'-small' if small else ''}.png"
    if not (ASSETS_DIR / name).exists():
        return ""
    return f'<img src="{base}assets/{name}" alt="" class="{cls} pglow pc-{slug}">'


# Nationality, by player. Everyone else is English.
NATIONS = {"dp": ("wales", "Wales")}


def _flag_html(slug: str, base: str) -> str:
    code, label = NATIONS.get(slug, ("england", "England"))
    return f'<img class="flag" src="{base}assets/flags/{code}.svg" alt="{label}" title="{label}">'


def _name_cell(name: str, slug: str | None, base: str) -> str:
    """A MOD player's name with his badge, linked to his page. Others get the plain name."""
    if not slug:
        return escape(name)
    return (f'<a class="pname" href="{base}players/{slug}.html">'
            f'{_player_logo(slug, base, "namelogo", small=True)}{escape(name)}</a>')


def _slugs_by_sid(roster: list[dict]) -> dict[str, str]:
    return {sid: p["slug"] for p in roster for sid in p.get("steamids", [p["steamid"]])}


AI_NOTE = "from our demos, so treat it as a guide: it can get things wrong."


def _ai_note() -> str:
    return f'<p class="ainote"><b>Written by AI</b> {escape(AI_NOTE)}</p>'


SITE_URL = "https://www.pro-hl.com/"
SITE_DOMAIN = "www.pro-hl.com"   # written to docs/CNAME so GitHub Pages serves the site on our own domain
SITE_DESC = "MOD's CS2 matches, broken down from the demos: results, player stats, reviews and the caller's playbook."


# A different CS2 picture behind each page, all in the Dust2 tones (sitebuild/assets/bg).
PAGE_BG = {"What's new": "dust2_1", "Caller": "mirage", "Clubhouse Stats": "inferno", "Practice": "ancient", "Help": "nuke", "Playbook": "mirage_2"}
VARIANTS = {"Home": 1, "What's new": 2, "Caller": 3, "Clubhouse Stats": 1, "Practice": 2, "Help": 3, "Playbook": 3,
            "Treb": 1, "Sy ✪": 2, "rosso": 3, "dP^": 1, "SandZ": 2}
# Dust2 theme: the picture behind each player page. Every other page takes one of the Dust2 pictures in turn.
PLAYER_BG = {"sy": "dust2_2", "dp": "dust2_3", "treb": "dust2_1"}


_SKIP_BLOCKS = re.compile(r"(<script\b.*?</script>|<style\b.*?</style>|<svg\b.*?</svg>|<title\b.*?</title>"
                          r"|<select\b.*?</select>|<textarea\b.*?</textarea>|<[^>]+>)", re.S | re.I)


def _keep_name_case(html_: str, roster: list[dict]) -> str:
    """Headings and labels are set in capitals, but our names keep their own spelling (Treb, not
    TREB; SandZ, not SANDZ). Wrap each name in page text in a span that keeps its case. Tags,
    scripts, styles, SVG drawings and the page title are left alone."""
    names = sorted({p["name"].replace("\u272a", "").strip() for p in roster}, key=len, reverse=True)
    if not names:
        return html_
    rx = re.compile(r"(?<![\w^])(" + "|".join(re.escape(n) for n in names) + r")(?![\w^])")
    parts = _SKIP_BLOCKS.split(html_)
    return "".join(part if i % 2 else rx.sub(r'<span class="nm">\1</span>', part) for i, part in enumerate(parts))


def _variant(title: str) -> int:
    """Which of a theme's pictures a page shows (1 to 3): fixed per page, so it only changes when you move
    page. The menu pages take turns, and match pages go in match order, so neighbours never match."""
    if title in VARIANTS:
        return VARIANTS[title]
    m_ = re.match(r"Match (\d+)", title)
    if m_:
        return int(m_.group(1)) % 3 + 1
    return zlib.crc32(title.encode("utf-8")) % 3 + 1


# The LATEST bar's items, set once per build by build_site (Treb, 31 Dec 2026).
NEWS: list = []


def _shell(title: str, body: str, roster: list[dict], base: str, desc: str | None = None,
           bg: str | None = None, top: str = "") -> str:
    bg = bg or PAGE_BG.get(title)
    body = _keep_name_case(body, roster)
    def ic(name: str) -> str:
        url = f"{base}assets/icons/{name}.png"
        return f'<i class="ni" style="-webkit-mask-image:url({url});mask-image:url({url})" aria-hidden="true"></i>'
    players = "".join(f'<a class="pc-{p["slug"]}" href="{base}players/{p["slug"]}.html">'
                      f'<img class="nshirt" src="{base}assets/shirts/{p["slug"]}-small.webp" alt="">{escape(p["name"])}</a>'
                      for p in roster)
    links = [f'<a href="{base}index.html">{ic("home")}Home</a>',
             f'<a href="{base}whatsnew.html">{ic("new")}What\'s new</a>',
             f'<a href="{base}clubhouse.html">{ic("clubhouse")}Clubhouse</a>',
             f'<a href="{base}blog.html">{ic("write")}Blog</a>',
             '<div class="navdrop navplayers"><button type="button" class="navdroplabel" aria-haspopup="true">'
             f'{ic("players")}Players</button><div class="navmenu">{players}</div></div>',
             '<div class="navdrop navteam"><button type="button" class="navdroplabel" aria-haspopup="true">'
             f'{ic("team")}Team</button><div class="navmenu">'
             f'<a href="{base}caller.html">{ic("caller")}Caller</a>'
             f'<a href="{base}practice.html">{ic("practice")}Practice</a>'
             f'<a href="{base}playbook.html">{ic("playbook")}Playbook</a>'
             f'<a class="navwrite" href="{base}write.html">{ic("write")}Write a post</a></div></div>',
             f'<a href="{base}index.html#matches">{ic("matches")}Matches</a>',
             f'<a href="{base}help.html">{ic("help")}Help</a>']
    return (
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)} | MOD</title>"
        f'<meta name="description" content="{escape(desc or SITE_DESC)}">'
        f'<meta property="og:site_name" content="MOD: Back for Glory">'
        f'<meta property="og:title" content="{escape(title)} | MOD">'
        f'<meta property="og:description" content="{escape(desc or SITE_DESC)}">'
        f'<meta property="og:image" content="{SITE_URL}assets/logo.png">'
        '<meta property="og:type" content="website"><meta name="twitter:card" content="summary">'
        '<meta name="theme-color" content="#2FD8F0">'
        f'<link rel="icon" href="{base}assets/logo-small.png">' + themes.HEAD_SCRIPT +
        f'<link rel="stylesheet" href="{base}assets/style.css?v={CSS_VERSION}"></head>'
        + f'<body class="{f"bg-{bg} " if bg else ""}v{_variant(title)}"><div class="bgpic" aria-hidden="true"></div>' +
        '<div class="topsite"><span>www.Pro-HL.com</span><span>www.TeamMOD.co.uk</span></div>'
        f'<header><a class="brand" href="{base}index.html"><img src="{base}assets/logo-small.png" alt="" class="logo">MOD</a>'
        '<input type="checkbox" id="navtoggle" class="navtoggle">'
        '<label for="navtoggle" class="navbtn" aria-label="Menu">Menu</label>'
        f'<nav>{"".join(links)}</nav>{themes.picker_html()}{media.music_html(base)}'
        + newsbar.html(NEWS, base) + f"</header>{top}<main>{body}</main>"
        '<div class="graffwall" aria-hidden="true"></div>'
        "<footer>Numbers come from the match demos. Opponents are shown as Opponent 1 to 5.<br>"
        "Coach's notes, reviews and caller's views are written by AI and can get things wrong."
        + "".join(f"<br>{escape(c)}" for c in media.credits())
        + "</footer>"
        "</body></html>\n"
    )


def _table(headers: list[str], rows: list[list], cls: str = "") -> str:
    head = "".join(f"<th>{escape(str(h))}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return (f'<div class="tablewrap"><table class="{cls}"><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


def _fmt(v, suffix: str = "") -> str:
    return "n/a" if v is None else escape(f"{v}{suffix}")


def _map_visual(map_name: str, cls: str, base: str, maps: set[str]) -> str:
    logo = (map_name or "").replace("de_", "")
    if logo and (MAPLOGO_DIR / f"{logo}.svg").exists():
        return (f'<img class="{cls} maplogo" src="{base}assets/maplogos/{escape(logo)}.svg" '
                f'alt="{escape(map_label(map_name))} logo" loading="lazy">')
    if map_name in maps:
        folder = "maps/thumbs" if cls == "thumb" else "maps"
        return (f'<img class="{cls}" src="{base}assets/{folder}/{escape(map_name)}.png" '
                f'alt="{escape(map_label(map_name))} overview" loading="lazy">')
    return f'<div class="{cls} banner">{escape(map_label(map_name))}</div>'



def _type_badge(m: Match, roster: list[dict]) -> str:
    kind = match_type(m, roster)
    cls = {"MOD": "mod", "Part MOD": "part", "Solo": "solo", "FACEIT": "faceit"}[kind]
    return f'<span class="mtype {cls}">{kind}</span>'

def _result_badge(m: Match) -> str:
    cls, letter = {"win": ("win", "W"), "draw": ("draw", "D")}.get(m.summary["score"]["result"], ("loss", "L"))
    return f'<span class="badge {cls}">{letter}</span>'


MOTM_RULE = ("Man of the match: the MOD player with the best combined rank for ADR "
             "and KAST (K/D breaks a tie). Stand-ins can't win.")


def _motm_text(m: Match, roster_sids) -> str:
    p = motm(m, roster_sids)
    if p is None:
        return "-"
    return (f'{escape(display_name(m, p, roster_sids))} '
            f'({_fmt(p["adr"])} ADR, {_fmt(p["kast_pct"], "%")} KAST)')


def ordinal(n: int) -> str:
    """1 -> 1st, 2 -> 2nd, 11 -> 11th."""
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def place_text(pl: dict) -> str:
    """A player's place in the server for one game, e.g. "1st of 10"."""
    return f'{ordinal(pl["rank"])} of {pl["of"]}'


def _finish(score):
    """Turn an average placing score (10 best) into an average finish (1st best)."""
    return None if score is None else 11 - score


RATING_NOTE = ("Rating 1.0 is HLTV's published formula (kills, survival and multi-kill rounds "
               "per round); about 1.00 is average. Placing is where that rating finished among "
               "everyone in the server: 1st of 10 is the best, 10th of 10 the worst. It doesn't count damage, utility "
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
        "(the average). This part counts at 70%.</li>"
        "<li><b>Multi-kills:</b> points per round, divided by 1.277 (the average). A round with "
        "1 kill scores 1 point, 2 kills 4, 3 kills 9, 4 kills 16, an ace 25, so big rounds count "
        "for a lot more.</li>"
        "</ul>",
        "<p><b>Rating:</b> add the kills score, 70% of the survival score and the multi-kill "
        "score, then divide by 2.7.</p>",
        "<p>A player's overall rating comes from his totals across all his games, "
        "not an average of the game ratings.</p>",
        "<p><b>Server placing:</b> in each game, all 10 players in the server (both "
        "teams) are ranked by their rating for that game, from 1st (best) to 10th (worst). The average "
        "finish is the average of those places across a player's games, so lower is better and 5.5 is the middle.</p>",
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
                f"<p><b>Worked example: {escape(name)}, {escape(label)}.</b></p><ul>"
                f"<li><b>Kills:</b> {rp['kills']} kills in {r} rounds is {rp['kills'] / r:.2f} a round. "
                f"Divided by the average of 0.679, that scores {rp['kill']:.2f}.</li>"
                f"<li><b>Survival:</b> alive at the end of {rp['survived']} of {r} rounds is "
                f"{rp['survived'] / r:.2f}. Divided by the average of 0.317, that scores "
                f"{rp['survival']:.2f}.</li>"
                f"<li><b>Multi-kills:</b> {n1} one-kill, {n2} two-kill, {n3} three-kill, {n4} four-kill "
                f"and {n5} five-kill rounds make {rp['points']} points, or {rp['points'] / r:.2f} a round. "
                f"Divided by the average of 1.277, that scores {rp['multi']:.2f}.</li>"
                f"<li><b>Rating:</b> {rp['kill']:.2f} plus 70% of {rp['survival']:.2f} plus "
                f"{rp['multi']:.2f}, divided by 2.7, is <b>{rp['rating']:.2f}</b>.</li></ul>")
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
    res = {"win": "W", "draw": "D"}.get(sc["result"], "L")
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


OVERALL_NOTE = ("The overall score is the average of the area scores on the card, with every area "
                "counted equally. It isn't a skill rating: it shows how his all-round game compares "
                "with the players in the servers we play. Unlike the server placing, which only "
                "looks at kills and survival, it also counts utility, trading and discipline.")


def _overall_html(card: dict, label: str) -> str:
    score = reportcard.overall(card)
    if score is None:
        return ""
    return (f'<div class="overall {_cls(score)}"><div class="overallnum">{score:.1f}'
            f'<span>/10</span></div><div><div class="overalllabel">{escape(label)}</div>'
            f'{_grade(score)}{_bar(score)}<p class="small">{escape(OVERALL_NOTE)}</p></div></div>')


CARD_NOTE = ("How the scores work: each stat is ranked against everyone in the same game (both "
             "teams) and scored from 1 to 10, the same way as the server placing, so 10 means best "
             "in that game. An area's score is the average of its stats, and the overall card "
             "averages all his games. 7 or more is Strong, 4 or less is Work on, and anything in "
             "between is Average. Discipline is compared with our side only, because the demos "
             "only give that detail for us. Positioning isn't scored, because the demos only show "
             "which area of the map a player was in, not the angle he held.")

_AREA_METRICS = {a: [m[0] for m in ms] for a, _n, ms in reportcard.LOBBY_AREAS + reportcard.SIDE_AREAS}
_SHORT = {"Opening duels": "Openings", "Staying alive": "Alive"}


def _cls(score: float) -> str:
    return {"Strong": "strong", "Average": "avg", "Work on": "weak"}[reportcard.verdict(score)]


def _grade(score: float) -> str:
    return (f'<span class="grade {_cls(score)}">{score:.1f}/10, '
            f'{reportcard.verdict(score)}</span>')


def _bar(score: float) -> str:
    return (f'<span class="bar" aria-hidden="true"><span class="fill {_cls(score)}" '
            f'style="width:{score * 10:.0f}%"></span></span>')


def _best_worst_line(card: dict) -> str:
    best, worst = reportcard.strengths_and_work_ons(card)
    if not best:
        return ""
    return (f'<p class="cardline"><b>Best areas:</b> {escape(" and ".join(best))}. '
            f'<b>Weakest areas:</b> {escape(" and ".join(worst))}.</p>')


def _area_box(area: str, score: float, body: str, label: str) -> str:
    """One report card area as a single box: name, meaning, score, then detail."""
    meaning = reportcard.AREA_INFO[area][0]
    return (f'<div class="areabox {_cls(score)}"><div class="areahead"><b>{escape(area)}</b>'
            f'{_grade(score)}</div>{_bar(score)}'
            f'<p class="small">{escape(meaning)}</p>'
            f'<p class="tip"><b>{escape(label)}</b> {body}</p></div>')


def _match_card_table(card: dict) -> str:
    boxes = []
    for area in reportcard.AREA_NAMES:
        if area not in card:
            continue
        v = card[area]
        detail = "<br>".join(f"{escape(lab)}: <b>{escape(val)}</b> (game average {escape(avg)})"
                             for lab, val, avg in v["metrics"])
        boxes.append(_area_box(area, v["score"], detail, "His numbers:"))
    return '<div class="areagrid">' + "".join(boxes) + "</div>"


def _career_card_html(matches: list[Match], ids) -> str:
    card = reportcard.career_card(matches, ids)
    if not card:
        return ""
    games = max(v["games"] for v in card.values())
    boxes = [_area_box(a, card[a]["score"], escape(reportcard.AREA_INFO[a][1]), "How to improve:")
             for a in reportcard.AREA_NAMES if a in card]
    html_ = (f"<section><h2>Report card</h2><p>Across all {games} of his games.</p>"
             + _overall_html(card, "Overall score")
             + _best_worst_line(card)
             + '<div class="areagrid">' + "".join(boxes) + "</div>")
    own = [m for m in matches if reportcard.match_card(m, ids)]
    if own:
        last = own[-1]
        lc = reportcard.match_card(last, ids)
        html_ += (f"<details><summary>His latest game: {escape(_game_label(last))}</summary>"
                  + f'<p class="cardline"><b>Overall:</b> {_grade(reportcard.overall(lc))}</p>'
                  + _best_worst_line(lc) + _match_card_table(lc) + "</details>")
    return html_ + f'<p class="legend">{escape(CARD_NOTE)}</p></section>'


def _match_cards_html(match: Match, roster: list[dict]) -> str:
    cards = [(p, reportcard.match_card(match, p.get("steamids", [p["steamid"]]))) for p in roster]
    cards = [(p, c) for p, c in cards if c]
    if not cards:
        return ""
    areas = [a for a in reportcard.AREA_NAMES if any(a in c for _p, c in cards)]
    grid = [[_name_cell(p["name"], p["slug"], "../"),
             f'<b class="grade {_cls(reportcard.overall(c))}">{reportcard.overall(c):.1f}</b>'] + [
        (f'<span class="grade {_cls(c[a]["score"])}">{c[a]["score"]:.1f}</span>' if a in c else "n/a")
        for a in areas] for p, c in cards]
    parts = [f"<details><summary>{escape(p['name'])}: the detail</summary>"
             + f'<p class="cardline"><b>Overall:</b> {_grade(reportcard.overall(c))}</p>'
             + _best_worst_line(c) + _match_card_table(c) + "</details>" for p, c in cards]
    return ("<section><h2>Report cards</h2><p>Scores out of 10 against everyone in this game. "
            "Open a player for his numbers.</p>"
            + _table(["Player", "Overall"] + [_SHORT.get(a, a) for a in areas], grid, "cardgrid")
            + "".join(parts) + f'<p class="legend">{escape(CARD_NOTE)}</p></section>')


def _more_numbers_html(matches: list[Match], ids) -> str:
    d = insights.player_detail(matches, ids)
    if not d["games"]:
        return ""
    r, k, de = d["rounds"], d["kills"], d["deaths"]
    pc = lambda a, b: f"{round(100 * a / b)}%" if b else "n/a"
    mk = d["mk"]
    general = _table(["Measure", "All his games"], [
        ["Rounds with 2 / 3 / 4 / 5 kills", f'{mk["2k"]} / {mk["3k"]} / {mk["4k"]} / {mk["5k"]}'],
        ["Clutches won (last player alive)", f'{d["clutch_won"]} of {d["clutch_tries"]}'],
        ["Clutches won against one or two", f'{d["small_won"]} of {d["small_tries"]}'],
        ["Flashes thrown", d["flashes"]],
        ["Enemies blinded per flash", f'{d["enemies_flashed"] / d["flashes"]:.2f}' if d["flashes"] else "n/a"],
        ["Teammates blinded", d["team_flashed"]],
        ["Grenade damage per round", f'{d["util_dmg"] / r:.1f}'],
        ["AWP kills", f'{d["awp"]} ({pc(d["awp"], k)} of his kills)'],
        ["Deaths in the first 30 seconds", f'{d["early_deaths"]} ({pc(d["early_deaths"], de)} of his deaths)'],
        ["Rounds he died without doing damage", f'{d["zero_dmg_deaths"]} ({pc(d["zero_dmg_deaths"], r)} of rounds)'],
    ])
    side_rows = [[s, v["rounds"], f'{v["dmg"] / v["rounds"]:.1f}', f'{100 * v["kast"] / v["rounds"]:.0f}%']
                 for s, v in d["side"].items() if v["rounds"]]
    style = insights.play_style(matches, ids)
    style_rows = [[s, v["rounds"], pc(v["duels"], v["rounds"]), f'{v["duels_won"]} of {v["duels"]}',
                   pc(v["survived"], v["rounds"]),
                   f'{v["median_death"]:.0f} seconds' if v["median_death"] is not None else "n/a"]
                  for s, v in style.items()]
    maps = insights.by_map(matches, ids)
    map_rows = [[escape(map_label(mp)), v["games"], record_text(v["won"], v["lost"], v.get("drawn", 0)), f'{v["adr"]:.1f}',
                 f'{v["rating"]:.2f}' if v["rating"] is not None else "n/a"] for mp, v in maps.items()]
    return ("<section><h2>More numbers (all games)</h2>" + general
            + "<h3>By side</h3>" + _table(["Side", "Rounds", "ADR", "KAST"], side_rows)
            + "<h3>How he plays (full-buy rounds)</h3>"
            + _table(["Side", "Rounds", "Takes the first fight", "First fights won", "Survives",
                      "Typical time of death"], style_rows)
            + '<p class="legend">Typical time of death is the middle value: half his deaths come '
              "before it and half after. Later means he tends to stay alive longer.</p>"
            + "<h3>By map</h3>" + _table(["Map", "Games", "Won-lost", "ADR", "Rating 1.0"], map_rows)
            + _aim_html(matches, ids) + "</section>")


def _aim_html(matches: list[Match], ids) -> str:
    a = insights.aim_totals(matches, ids)
    if not a["games"]:
        return ("<h3>Aim</h3><p>Accuracy, head hits, first-shot accuracy and shots on the move are "
                "recorded from games added after 16 December 2026, so they'll appear here once the "
                "next games are in.</p>")
    pc = lambda x, n: f"{100 * x / n:.0f}%" if n else "n/a"
    rows = [
        ["Accuracy (shots that hit an enemy)", pc(a["hits"], a["shots"]), f'{a["hits"]} of {a["shots"]} shots'],
        ["Hits to the head", pc(a["head_hits"], a["hits"]), f'{a["head_hits"]} of {a["hits"]} hits'],
        ["First-shot accuracy", pc(a["first_shot_hits"], a["first_shots"]),
         f'{a["first_shot_hits"]} of {a["first_shots"]} first shots'],
        ["Shots fired on the move (fewer is better)", pc(a["moving_shots"], a["shots_with_speed"]),
         f'{a["moving_shots"]} of {a["shots_with_speed"]} shots'],
    ]
    games = a["games"]
    return ("<h3>Aim</h3>" + (f"<p>From the {games} games that record it.</p>" if games != 1 else "<p>From the one game that records it.</p>")
            + _table(["Measure", "Rate", "Count"], rows)
            + '<p class="legend">Gun shots only (no knife, zeus or grenades). A first shot is the '
              "first after a second or more without firing, and it counts if it hit. A shot is on "
              "the move if he was going faster than about a third of running speed, when shots "
              "start to spread.</p>")


def _premier_html(matches: list[Match], ids, name: str, main_id: str | None = None) -> str:
    """Actual Premier against a rough guide to the rating his play points to.
    The actual rating is his main account's: a second account has its own, lower rating."""
    model = insights.premier_model(matches)
    e = insights.premier_estimate(matches, ids, model)
    prem, pm = insights.latest_premier(matches, [main_id] if main_id else ids)
    if not e:
        return ""
    n = escape(name)
    lo, hi = e["guide_low"], e["guide_high"]
    lines = [f"<p><b>How {n} plays, rough guide:</b> like a <b>{lo:,} to {hi:,}</b> player "
             f"(the middle half of his {e['games']} rated games).</p>"]
    if prem:
        if prem > hi:
            verdict = "above the guide: in the games we have, he hasn't been playing at his rating's level."
        elif prem < lo:
            verdict = "below the guide: he's playing better than his rating, so it should climb if he keeps this up."
        else:
            verdict = "inside the guide, so it fits how he plays."
        lines.append(f"<p><b>Actual Premier:</b> {prem:,} (after {escape(_game_label(pm))}), {verdict}</p>")
    faceit = e["faceit_guide_low"] if e["faceit_guide_low"] == e["faceit_guide_high"] \
        else f"{e['faceit_guide_low']} to {e['faceit_guide_high']}"
    lines.append(
        "<details><summary>How this works, and why it's only a guide</summary>"
        f"<p>In each of his games we compare his Rating 1.0 and ADR with the average player in that lobby, "
        f"and turn the gap into Premier points. Across all {model['games']} rated games ({model['n']} "
        f"player-games), each 1,000 Premier above the lobby goes with only about "
        f"{model['rating']['slope'] * 1000:.3f} more Rating 1.0 and {model['adr']['slope'] * 1000:.1f} more ADR. "
        "That link is loose, so small differences in a game move the figure a long way. That's why we show "
        "the middle half of his games rather than one number.</p>"
        "<p>It reads entry players high and anchors low, because entries do more damage. Premier itself moves "
        "with match results, not with how each player plays, and includes games we don't have.</p>"
        f"<p>Rough FACEIT level: {faceit}. There's no official link between Premier and FACEIT, so we use "
        f"{insights.FACEIT_GUIDE_SOURCE} as a rough guide only.</p></details>")
    return "<section><h2>Premier rating: actual and how he plays</h2>" + "".join(lines) + "</section>"


def _side_trends_html(matches: list[Match]) -> str:
    tr = insights.side_trends(matches)
    pc = lambda wl: f"{round(100 * wl[0] / wl[1])}% ({wl[0]} of {wl[1]})" if wl[1] else "n/a"
    rows = [[escape(map_label(mp)), d["games"], pc(d["T"]), pc(d["CT"]),
             f'T {d["latest"]["T"][0]}-{d["latest"]["T"][1] - d["latest"]["T"][0]}, '
             f'CT {d["latest"]["CT"][0]}-{d["latest"]["CT"][1] - d["latest"]["CT"][0]}']
            for mp, d in sorted(tr.items(), key=lambda kv: -kv[1]["games"])]
    return ("<section><h2>Sides by map</h2><p>Rounds won on each side, across all our games on that map, "
            "and the round score on each side in the latest game there.</p>"
            + _table(["Map", "Games", "T rounds won", "CT rounds won", "Latest game"], rows)
            + _sample_note(max((d["games"] for d in tr.values()), default=0), "games on our most played map")
            + "</section>")


def _sample_note(n: int, what: str = "games") -> str:
    """A short warning when a figure rests on fewer than SAMPLE_MIN games."""
    if n >= insights.SAMPLE_MIN:
        return ""
    return (f'<p class="small samplenote">Based on {n} {what}. Under {insights.SAMPLE_MIN}, '
            "so treat it as a guide, not proof.</p>")


def _form_cell(f: dict | None) -> str:
    if not f:
        return "n/a"
    if f.get("building"):
        return f'<span class="small">Needs {f["need"]} games, {f["games"]} so far</span>'
    cls = {"Up": "strong", "Down": "weak"}.get(f["trend"], "avg")
    return (f'<span class="grade {cls}">{f["trend"]}</span> '
            f'<span class="small">(Rating {f["rating"][0]:.2f} in his last {f["last"]}, '
            f'{f["rating"][1]:.2f} in the {f["last"]} before)</span>')


def _form_guide_table(f: dict) -> str:
    """Before form switches on: his last 10 games against all his games, clearly a guide only."""
    fmt = lambda v, spec: spec.format(v) if v is not None else "n/a"
    n = f["guide"]
    return (f"<h3>Last {n} games, a guide only</h3>"
            + _table(["Measure", f"Last {n} games", f"All {f['games']} games"],
                     [["Rating 1.0", fmt(f["rating"][0], "{:.2f}"), fmt(f["rating"][1], "{:.2f}")],
                      ["ADR", fmt(f["adr"][0], "{:.1f}"), fmt(f["adr"][1], "{:.1f}")],
                      ["Average finish (1st is best)", fmt(_finish(f["placing"][0]), "{:.1f}"), fmt(_finish(f["placing"][1]), "{:.1f}")]])
            + _sample_note(n))


def _form_html(matches: list[Match], ids) -> str:
    f = insights.form(matches, ids)
    if not f:
        return ""
    if f.get("building"):
        return ("<section><h2>Form guide</h2>"
                f"<p>Full form (his last {f['last']} games against the {f['last']} before) starts at "
                f"{f['need']} games. He has {f['games']}.</p>"
                + (_form_guide_table(f) if f.get("guide") else "") + "</section>")
    row = lambda lab, pair, fmt: [lab, fmt.format(pair[0]) if pair[0] is not None else "n/a",
                                  fmt.format(pair[1]) if pair[1] is not None else "n/a"]
    return (f"<section><h2>Form guide</h2><p>His last {f['last']} games against the {f['last']} before them. "
            f"Form: {_form_cell(f)}. Up or down means his Rating 1.0 moved by at least {insights.FORM_STEP:.2f}, "
            "more than luck alone usually explains.</p>"
            + _table(["Measure", f"Last {f['last']} games", f"The {f['last']} before"],
                     [row("Rating 1.0", f["rating"], "{:.2f}"), row("ADR", f["adr"], "{:.1f}"),
                      row("Average finish (1st is best)", (_finish(f["placing"][0]), _finish(f["placing"][1])), "{:.1f}")]) + "</section>")


def _overall_table_html(matches: list[Match], roster: list[dict]) -> str:
    """Home page: every player's overall report card score next to his server placing."""
    rows = []
    for p in roster:
        ids = p.get("steamids", [p["steamid"]])
        card = reportcard.career_card(matches, ids)
        score = reportcard.overall(card)
        if score is None:
            continue
        pls = [pl["score"] for m in matches for sid, pl in insights.server_placings(m).items() if sid in ids]
        place = f"{_finish(sum(pls) / len(pls)):.1f}" if pls else "n/a"
        rows.append((score, [_name_cell(p["name"], p["slug"], ""), _bar(score) + _grade(score), place,
                             _form_cell(insights.form(matches, ids))]))
    if not rows:
        return ""
    rows.sort(key=lambda r: -r[0])
    return ("<section><h2>Report card: overall</h2><p>Each player's overall report card score across "
            "all his games, next to his average server placing. The placing only looks at kills and "
            "survival. The overall score also counts utility, trading and discipline, so support "
            "players can score higher on it.</p>"
            + _table(["Player", "Overall score", "Average finish (1st is best)", "Form (last 5)"], [r for _s, r in rows], "overalltable")
            + f'<p class="legend">{escape(OVERALL_NOTE)}</p></section>')


def _premier_table_html(matches: list[Match], roster: list[dict]) -> str:
    model = insights.premier_model(matches)
    rows = []
    for p in roster:
        ids = p.get("steamids", [p["steamid"]])
        e = insights.premier_estimate(matches, ids, model)
        prem, _ = insights.latest_premier(matches, [p["steamid"]])  # main account's rating
        if not e:
            continue
        rows.append([e["estimate"], _name_cell(p["name"], p["slug"], ""),
                     f"{prem:,}" if prem else "n/a", f"{e['guide_low']:,} to {e['guide_high']:,}",
                     e["faceit_guide_low"] if e["faceit_guide_low"] == e["faceit_guide_high"]
                     else f"{e['faceit_guide_low']} to {e['faceit_guide_high']}"])
    if not rows:
        return ""
    rows = [r[1:] for r in sorted(rows, key=lambda r: -r[0])]
    return ("<section><h2>Premier: actual and how we play</h2>"
            "<p>\"Plays like\" is a rough guide: the Premier rating that usually goes with how each player performs "
            "against the lobbies we actually play, measured over every game that recorded the ratings. "
            "It shows the middle half of his games, and reads entry players high and anchors low. "
            "Open a player for more.</p>"
            + _table(["Player", "Actual Premier", "Plays like (rough guide)", "Rough FACEIT level"], rows)
            + f'<p class="legend">FACEIT levels are a rough guide from {escape(insights.FACEIT_GUIDE_SOURCE)}. '
              "There's no official conversion.</p></section>")


def _pct(rec) -> str:
    won, n = rec
    return f"{round(100 * won / n)}% ({won} of {n})" if n else "n/a"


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


def caller_text(note) -> str:
    """'SandZ', or 'Treb on CT, rosso on T' when each side had its own caller (Treb, 1 Jan 2027)."""
    by_side = insights.callers(note)
    if not by_side:
        return "not recorded"
    if len(set(by_side.values())) == 1 and len(by_side) == 2:
        return by_side["CT"]
    return ", ".join(f"{who} on {side}" for side, who in by_side.items())


def _caller_table(matches: list[Match], notes: dict) -> str:
    rec = insights.caller_record(matches, notes)
    if not rec:
        return "<p>No callers recorded yet.</p>"
    rows = [[escape(c), record_text(v["matches"][0], v["matches"][1] - v["matches"][0] - v.get("drawn", 0), v.get("drawn", 0)),
             _pct(v["rounds"])]
            for c, v in sorted(rec.items())]
    wld = "W-L-D" if any(v.get("drawn") for v in rec.values()) else "W-L"
    return (_table(["Caller", f"Matches {wld}", "Rounds won"], rows)
            + '<p class="legend">Only matches where the caller was recorded.'
            + (' Matches where each side had its own caller count for both callers, and each gets the rounds of the side he called.'
               if any(v.get("shared") for v in rec.values()) else '') + '</p>')



FORM_LAST = insights.SAMPLE_MIN
# Luck alone can move a 20-game average overall score by about 0.7 between two such spells
# (measured on our demos), so smaller changes count as level.
FORM_LEVEL = 0.7
GUIDE_LAST = insights.GUIDE_LAST


def _home_tiles(matches: list[Match], roster: list[dict] | None = None) -> str:
    """Home page headline cards: record, average Premier, last five and the current run,
    best and worst map, rounds by side."""
    rec = team_record(matches)
    kinds = {}
    for m in matches:
        k = kinds.setdefault(match_type(m, roster or []), [0, 0, 0])
        k[{"win": 0, "loss": 1, "draw": 2}[m.summary["score"]["result"]]] += 1
    names = {"MOD": "all five of us", "Part MOD": "with a stand-in"}
    split = ", ".join(f"{names.get(name, name)} {record_text(*v)}" for name, v in kinds.items()) if roster else ""
    # The team's average Premier is in the mission panel above, so it isn't repeated here.
    what = "Record" + (" (won-lost-drawn)" if rec["draws"] else "")
    tiles = [(record_text(rec["wins"], rec["losses"], rec["draws"]), f"{what}, {len(matches)} matches" + (f" ({split})" if split else ""))]
    last = matches[-5:]
    if last:
        res = last[-1].summary["score"]["result"]
        n = 0
        for m in reversed(matches):
            if m.summary["score"]["result"] != res:
                break
            n += 1
        verb = {"win": "won", "draw": "drawn"}.get(res, "lost")
        run = (f"{verb} the last {n}" if n > 1 else f"{verb} the latest")
        tiles.append(("".join(_result_badge(m) for m in last),
                      f"Last {len(last)} games, oldest to newest. We've {run}."))
    maps = [(k, *v) for k, v in rec["by_map"].items() if sum(v) >= 3]
    if len(maps) >= 2:
        rate = lambda t_: t_[1] / sum(t_[1:])
        best = max(maps, key=lambda t_: (rate(t_), sum(t_[1:])))
        worst = min(maps, key=lambda t_: (rate(t_), -sum(t_[1:])))
        for label, t_ in (("Best map", best), ("Worst map", worst)):
            n_ = sum(t_[1:])
            tiles.append((f"{escape(map_label(t_[0]))} {record_text(*t_[1:])}",
                          f"{label} ({n_} games, a guide only)" if n_ < insights.SAMPLE_MIN else label))
    if roster:
        sids = roster_sid_names(roster)
        counts: dict[str, int] = {}
        for m in matches:
            p_ = motm(m, sids)
            if p_ is not None:
                name = display_name(m, p_, sids)
                counts[name] = counts.get(name, 0) + 1
        if counts:
            top = max(counts.values())
            leaders = [n for n, c in counts.items() if c == top]
            tiles.append((f"{escape(' and '.join(leaders))} {top}",
                          f"Most man of the match awards ({len(matches)} matches)"))
    tot = {"CT": [0, 0], "T": [0, 0]}
    for d in insights.side_trends(matches).values():
        for s in tot:
            tot[s][0] += d[s][0]; tot[s][1] += d[s][1]
    if tot["CT"][1] and tot["T"][1]:
        tiles.append((f'CT {100 * tot["CT"][0] / tot["CT"][1]:.0f}%  T {100 * tot["T"][0] / tot["T"][1]:.0f}%',
                      f'Rounds won by side'))
    return ('<section class="tiles hometiles">' + "".join(
        f'<div class="tile"><span class="big{" badges" if "badge" in big else ""}">{big}</span><span>{small}</span></div>'
        for big, small in tiles)
        + "</section>")


def _in_form_html(matches: list[Match], roster: list[dict]) -> str:
    """Home page: one card per player. His overall score across all his games, and his form:
    the last FORM_LAST games against the FORM_LAST before them, once he has enough games."""
    cards = []
    need = 2 * FORM_LAST
    for p in roster:
        ids = p.get("steamids", [p["steamid"]])
        scores = [reportcard.overall(reportcard.match_card(m, ids)) for m in matches if player_rows(m, ids)]
        scores = [s for s in scores if s is not None]
        if not scores:
            continue
        every = sum(scores) / len(scores)
        headline = every  # the big number on the card, used to put the cards in order
        if len(scores) >= need:
            recent = sum(scores[-FORM_LAST:]) / FORM_LAST
            before = sum(scores[-need:-FORM_LAST]) / FORM_LAST
            headline = recent
            diff = round(recent, 1) - round(before, 1)
            way, cls = (("Up", "strong") if diff >= FORM_LEVEL else ("Down", "weak") if diff <= -FORM_LEVEL
                        else ("Level", "avg"))
            lines = (f'<span class="fnum"><b>{recent:.1f}</b> last {FORM_LAST}</span>'
                     f'<span class="fnum">{before:.1f} the {FORM_LAST} before</span>'
                     f'<span class="grade {cls}">{way}</span>')
        else:
            ten = scores[-GUIDE_LAST:]
            t10 = sum(ten) / len(ten)
            lines = (f'<span class="fnum"><b>{every:.1f}</b> all {len(scores)} games</span>'
                     f'<span class="fnum guide">{t10:.1f} last {len(ten)}, a guide only</span>')
        cards.append((-round(headline, 1),
            f'<a class="formcard" href="players/{p["slug"]}.html">'
            f'{_player_logo(p["slug"], "", "chiplogo", small=True)}<span class="fname">{escape(p["name"])}</span>'
            + lines + "</a>"))
    cards = [html for _key, html in sorted(cards, key=lambda c: c[0])]  # highest score first; ties keep roster order
    return ("<section><h2>Players: who's in form</h2>"
            f'<p class="small">Overall score out of 10, best first. Form (last {FORM_LAST} games against the '
            f"{FORM_LAST} before) starts once a player has {need} games. Tap a card for his page.</p>"
            f'<div class="formcards">{"".join(cards)}</div></section>')


def _when(m: Match) -> str:
    """The best date we have: when the demo file was saved (newer demos), else when it was added."""
    played = (m.summary.get("played_on") or "")[:10]
    if played:
        return f"played {_day(played.replace('-', ''))}"
    saved = (m.summary.get("demo_saved_at") or "")[:10]
    if saved:
        return f"demo saved {_day(saved.replace('-', ''))}"
    return f"added {_added(m)}"


def _added(m: Match) -> str:
    """When the demo was added (the demo files don't hold the date the game was played)."""
    return _day(m.stats_path.name[:8])


def _day(stamp: str) -> str:
    """'20261217' -> '17 Dec'."""
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    try:
        return f"{int(stamp[6:8])} {months[int(stamp[4:6]) - 1]}"
    except (ValueError, IndexError):
        return ""


def _latest_match_html(matches: list[Match], roster: list[dict]) -> str:
    if not matches:
        return ""
    m, n = matches[-1], len(matches)
    s = m.summary["score"]
    won = s["result"] == "win"
    lob = insights.lobby_strength(m)
    return (_mapbg_open("latest", m.map, "") + '<h2>Latest match</h2><div class="latestcard">'
            + _map_visual(m.map, "thumb big", "", _available_maps())
            + f'<div><p class="latestscore">{escape(map_label(m.map))} {s["my_team"]}-{s["opponents"]} '
            f'{_result_badge(m)}</p><p class="lateststars">{closeness.stars_html(m)}</p>'
            f'<p>Match {n}, {_when(m)}. '
            f'{"We won" if won else "We lost"}. Man of the match: {_motm_text(m, roster_sid_names(roster))}.</p>'
            + (_strength_bar(lob, winpredict.predictions(matches).get(m.match_id)) if lob else "")
            + f'<a class="cta" href="matches/{m.match_id}.html">Read the review</a></div></div></section>')


def _latest_focus(player: dict, matches: list[Match], roster: list[dict]):
    """(match label, match, practice focus text) from the newest review that has one for him."""
    for i in range(len(matches) - 1, -1, -1):
        m = matches[i]
        if not m.review_path or player_rows(m, player.get("steamids", [player["steamid"]])) is None:
            continue
        _rest, parts = split_player_sections(public_sections(m.review_path.read_text(encoding="utf-8")))
        sec = parts.get(_norm(player["name"]))
        if not sec:
            continue
        f = re.search(r"\*\*Practice focus:\*\*\s*(.+?)(?=\n\s*\n|\n\*\*|\Z)", sec, flags=re.S)
        if not f:
            continue
        text = _cross_match_scrub(" ".join(f.group(1).split()), matches, roster)
        return match_label(m), m, text[:1].upper() + text[1:]
    return None


def _start_here_html(player: dict, matches: list[Match], roster: list[dict]) -> str:
    """Player page: his practice focus from his latest review."""
    got = _latest_focus(player, matches, roster)
    if not got:
        return ""
    n, m, text = got
    return ('<section class="starthere"><h2>Start here</h2>'
            f'<p class="small">Your practice focus from your latest review: '
            f'<a href="../matches/{m.match_id}.html">{escape(n)}</a>. '
            "Written by AI from the demo, so treat it as a guide.</p>"
            f"{render_markdown(text)}</section>")


def _area(name: str) -> str:
    """The game's area names, spaced for reading: BombsiteA to Bombsite A, CTSpawn to CT Spawn."""
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)
    return re.sub(r"(?<=[a-z])of ", " of ", spaced)  # TopofMid: "Top of Mid", not "Topof Mid"


def _group(title: str, parts: list[str]) -> str:
    """Several sections under one closed heading: each keeps its own heading, one level down."""
    inner = []
    for p in parts:
        if not p:
            continue
        p = re.sub(r"^<section(?: class=\"([^\"]*)\")?>", lambda m_: f'<div class="subsec {m_.group(1) or ""}">', p, count=1)
        if p.endswith("</section>"):
            p = p[: -len("</section>")] + "</div>"
        p = re.sub(r"<(/?)h3\b", r"<\1h4", p)
        p = re.sub(r"<(/?)h2\b", r"<\1h3", p)
        inner.append(p)
    return _fold(f"<section><h2>{escape(title)}</h2>{''.join(inner)}</section>") if inner else ""


def _fold(html_: str, title: str | None = None) -> str:
    """Turn a section into one that starts closed, with its heading as the button."""
    if not html_:
        return ""
    if title:
        html_ = re.sub(r"^<section([^>]*)>", lambda m_: f"<section{m_.group(1)}><h2>{escape(title)}</h2>", html_, count=1)
    html_ = re.sub(r"^<section([^>]*)><h2>(.*?)</h2>",
                   lambda m_: f'<section{m_.group(1)}><details class="fold"><summary><h2>{m_.group(2)}</h2></summary>',
                   html_, count=1, flags=re.S)
    return html_[: -len("</section>")] + "</details></section>" if html_.endswith("</section>") else html_


def _mission_html(matches: list[Match], roster: list[dict]) -> str:
    """Home page: the team's Premier goal, where we are now, and how we've moved since ratings
    were first recorded. Main accounts only, so a game on an alt doesn't drag the line around."""
    path = Path(__file__).parent / "goals.json"
    if not path.exists():
        return ""
    g = json.loads(path.read_text(encoding="utf-8"))
    team_goal, each_goal = g["team_average"], g["each_player"]
    history, first = [], None
    for i in range(len(matches)):
        vals = [insights.latest_premier(matches[: i + 1], [p["steamid"]])[0] for p in roster]
        if all(vals):
            avg = sum(vals) / len(vals)
            sc = matches[i].summary["score"]
            opp = (insights.lobby_strength(matches[i]) or {}).get("opp")
            history.append((f"Match {i + 1}: {map_label(matches[i].map)} {sc['my_team']}-{sc['opponents']}",
                            round(avg), opp, sc["result"]))
            first = first or (i + 1, vals, avg)
    if not history:
        return ""
    now = [insights.latest_premier(matches, [p["steamid"]])[0] for p in roster]
    avg = sum(now) / len(now)
    pct = min(100, 100 * avg / team_goal)
    reached = sum(1 for v in now if v >= each_goal)
    n0, vals0, avg0 = first
    diff = avg - avg0
    move = (f"up {diff:,.0f}" if diff >= 1 else f"down {-diff:,.0f}" if diff <= -1 else "level")
    rows = []
    for p, v, v0 in sorted(zip(roster, now, vals0), key=lambda z: -z[1]):
        d = v - v0
        rows.append(
            f'<div class="goalrow">{_name_cell(p["name"], p["slug"], "")}'
            f'<span class="bar" aria-hidden="true"><span class="fill {"strong" if v >= each_goal else "avg"}" '
            f'style="width:{min(100, 100 * v / each_goal):.0f}%"></span></span>'
            f'<span class="goalnum"><b>{v:,}</b> '
            + (f'<span class="grade strong">Reached</span>' if v >= each_goal else f"{each_goal - v:,} to go")
            + f'<span class="small"> ({"up" if d >= 0 else "down"} {abs(d):,} since match {n0})</span></span></div>')
    return (f'<section class="mission"><h2>Our mission</h2><p class="missiontext">{escape(g["statement"])}</p>'
            f'<div class="goalteam"><span class="big">{avg:,.0f}</span> <span>of {team_goal:,} team average</span>'
            f'<span class="bar" aria-hidden="true"><span class="fill avg" style="width:{pct:.0f}%"></span></span>'
            f'<p>{max(0, team_goal - avg):,.0f} to go. {reached} of {len(now)} players above {each_goal:,}. '
            f"Team average {move} since match {n0}.</p></div>"
            f'<h3>Each player: goal {each_goal:,}</h3>{"".join(rows)}'
            '<details class="minifold"><summary>Team average by match</summary>'
            + charts.rating_vs_chart(history, team_goal, y_min=10000, y_max=team_goal * 1.1)
            + '<p class="okey"><i class="ok mod"></i>MOD <i class="ok opp"></i>Opponents '
            '<i class="ok wlwin"></i>Won <i class="ok wlloss"></i>Lost</p>'
            + '<p class="legend chartnote">MOD is the average of everyone\'s latest Premier rating after '
            "each game, main accounts only. Opponents is the other team's average going into the game, "
            "from the players who had a rating. The first "
            f"{n0 - 1} games didn't record ratings. Goal set {escape(g.get('set', ''))}.</p>"
            + _opp_bands_html(matches) + "</details></section>")

def _opp_bands_html(matches: list[Match]) -> str:
    """Win rate against teams of each rating range, with the games behind each bar."""
    bands = [b for b in insights.opponent_bands(matches) if b["games"]]
    if not bands:
        return ""
    games, won = sum(b["games"] for b in bands), sum(b["won"] for b in bands)
    bars = [(b["label"], 100 * b["won"] / b["games"],
             f'{b["label"]}: won {b["won"]} of {b["games"]}', False) for b in bands]
    return ("<h3>Win rate by the other team's rating</h3>"
            + '<div class="oppbands">' + charts.hbar_chart(bars, 100 * won / games, 100, charts.ACCENT, lambda v: f"{v:.0f}%",
                                "Win rate by the other team's average Premier",
                                value_labels=[f'{100 * b["won"] / b["games"]:.0f}% ({b["won"]} of {b["games"]})'
                                              for b in bands]) + "</div>"
            + f'<p class="legend chartnote">Our {games} games where we know the other team\'s rating. '
            f"The dashed line is our overall win rate: {won} of {games}. Each range has fewer than "
            f"{insights.SAMPLE_MIN} games, so treat it as a guide.</p>")


HOME_MATCHES = 10  # matches shown open on the home page; the rest sit one tap away


def render_home(matches: list[Match], roster: list[dict], team_md: str,
                notes: dict | None = None) -> str:
    notes = notes or {}
    sids = roster_sid_names(roster)
    maps = _available_maps()
    rec = team_record(matches)
    drew = rec["draws"] > 0
    map_rows = [[escape(map_label(k)), v[0], v[1]] + ([v[2]] if drew else []) for k, v in sorted(rec["by_map"].items())]
    match_rows = []
    for i, m in reversed(list(enumerate(matches, 1))):
        s = m.summary["score"]
        match_rows.append([
            _map_visual(m.map, "thumb", "", maps),
            f'<a href="matches/{m.match_id}.html">Match {i}: {escape(map_label(m.map))}</a>'
            f'<br><span class="small">{_when(m)}</span> {_type_badge(m, roster)}',
            f'{s["my_team"]}-{s["opponents"]} {_result_badge(m)}<br>{closeness.stars_html(m)}',
            _motm_text(m, sids),
        ])
    body = (
        '<div class="hero"><img src="assets/logo.png" alt="MOD team logo" class="herologo">'
        "<div><p class=\"est\">Established 1999</p><h1>MOD: Back for Glory</h1><p class=\"tagline\">Unfinished business. Same names, same hunger, one more run at the top.</p><p>Every game we play, broken down from the demos.</p></div></div>"
        + _mission_html(matches, roster)
        + _latest_match_html(matches, roster)
        + _home_tiles(matches, roster)
        + media.play_of_month_html(roster)
        + _in_form_html(matches, roster)
        + '<p class="small foldnote">Tap a heading below to open it.</p>'
        + _fold("<section><h2>Record by map</h2>" + _table(["Map", "Won", "Lost"] + (["Drawn"] if drew else []), map_rows)
                + _sample_note(max((sum(v) for v in rec["by_map"].values()), default=0),
                               "games on our most played map") + "</section>")
        + _fold("<section><h2>Team stats</h2><p>Every match, counted from the demos.</p>"
                + _table(["Measure", "Rounds won"], _team_stats_rows(matches, notes))
                + "<h2>By caller</h2>" + _caller_table(matches, notes) + "</section>")
        + _fold(_side_trends_html(matches)) + _fold(_overall_table_html(matches, roster))
        + _fold(_premier_table_html(matches, roster))
        + _fold('<section id="rating">' + _home_explainer(matches, roster) + "</section>", "How the ratings work")
        + _fold('<section class="prose">'
                + render_markdown(_cross_match_scrub(public_sections(team_md), matches, roster))
                + "</section>", "Team notes (written by AI)")
        + '<section id="matches"><h2>Latest matches</h2>'
        + _table(["", "Match", "Score", "Man of the match"], match_rows[:HOME_MATCHES], "matches")
        + (f'<details class="minifold"><summary>Older matches ({len(match_rows) - HOME_MATCHES})</summary>'
           + _table(["", "Match", "Score", "Man of the match"], match_rows[HOME_MATCHES:], "matches")
           + "</details>" if len(match_rows) > HOME_MATCHES else "")
        + f'<p class="legend">{escape(MOTM_RULE)}</p>'
        + "</section>"
    )
    rec_ = team_record(matches)
    last_ = matches[-1] if matches else None
    desc = (f"MOD CS2 record {record_text(rec_['wins'], rec_['losses'], rec_['draws'])} over {len(matches)} matches."
            + (f" Latest: {map_label(last_.map)} {last_.summary['score']['my_team']}-{last_.summary['score']['opponents']}."
               if last_ else ""))
    return _shell("Home", body, roster, "", desc, top=intro.intro_html(roster, matches))



TYPE_ORDER = ("MOD", "Part MOD", "Solo", "FACEIT")


def _split_by_type(player: dict, matches: list[Match], roster: list[dict]) -> dict:
    """His games grouped by match type, in TYPE_ORDER, leaving out types he hasn't played."""
    ids = player.get("steamids", [player["steamid"]])
    out = {k: [] for k in TYPE_ORDER}
    for m in matches:
        if player_rows(m, ids) is not None:
            out[match_type(m, roster)].append(m)
    return {k: v for k, v in out.items() if v}


def _type_key_html(player: dict, matches: list[Match], roster: list[dict]) -> str:
    """Under the overall score chart: what the dot colours mean and his average for each type."""
    ids = player.get("steamids", [player["steamid"]])
    bits = []
    for kind, games in _split_by_type(player, matches, roster).items():
        sc = reportcard.overall(reportcard.career_card(games, ids))
        if sc is None:
            continue
        guide = ", a guide only" if len(games) < insights.SAMPLE_MIN else ""
        bits.append(f'<span class="typekey"><i style="background:{charts.TYPE_COLOURS[kind]}"></i>'
                    f'{kind} {sc:.1f} ({len(games)} game{"" if len(games) == 1 else "s"}{guide})</span>')
    if not bits:
        return ""
    return ('<p class="legend chartnote">Dot colours show the match type. Average overall score: '
            + " ".join(bits) + "</p>")


def _by_type_html(player: dict, matches: list[Match], roster: list[dict]) -> str:
    """Player page: his numbers in MOD, Part MOD and Solo games side by side, plus all games."""
    ids = player.get("steamids", [player["steamid"]])
    groups = _split_by_type(player, matches, roster)
    if not groups:
        return ""
    cols = list(groups.items())
    if len(cols) > 1:
        cols.append(("All games", [g for _, gs in cols for g in gs]))

    def stats(games):
        t = player_totals(games, ids)
        wins = sum(1 for m in games if m.summary["score"]["result"] == "win")
        drawn = sum(1 for m in games if m.summary["score"]["result"] == "draw")
        pos = sum(1 for m in games if (lambda d: d["kills"] > d["deaths"])(player_rows(m, ids)))
        rt = insights.career_rating(games, ids)
        sc = reportcard.overall(reportcard.career_card(games, ids))
        n = len(games)
        return [str(n), record_text(wins, n - wins - drawn, drawn), f"{100 * wins / n:.0f}%",
                f'{t["kills"] / t["deaths"]:.2f}' if t["deaths"] else "n/a",
                f'{t["kills"] / n:.1f}', f'{t["kills"] / t["rounds"]:.2f}' if t["rounds"] else "n/a",
                _fmt(t["adr"]), _fmt(t["kast_pct"], "%"),
                f"{rt:.2f}" if rt is not None else "n/a",
                f"{sc:.1f}" if sc is not None else "n/a",
                f"{100 * pos / n:.0f}% ({pos} of {n})"]
    labels = ["Matches", "Record", "Win rate", "K/D", "Kills per game", "Kills per round", "ADR", "KAST",
              "Rating 1.0", "Overall score", "Positive K/D games"]
    data = [stats(g) for _, g in cols]
    rows = [[lab] + [d[i] for d in data] for i, lab in enumerate(labels)]
    head = ["Measure"] + [k for k, _ in cols]
    small = [k for k, g in cols if len(g) < insights.SAMPLE_MIN]
    note = (f'<p class="small samplenote">{", ".join(small)}: under {insights.SAMPLE_MIN} games, so a guide only. '
            "Win rate needs about 50 games before small gaps mean anything.</p>") if small else ""
    return ("<section class=\"bytype\"><h2>By match type</h2><p>His numbers split by who he played with. "
            "MOD: all five of us. Part MOD: two to four of us. Solo: one of us on his own. "
            "Rating 1.0 and the overall score are our own measures from the demos.</p>"
            + _table(head, rows, "bytypetable" + (" withall" if len(cols) > 2 else "")) + note + "</section>")


def _clip_how() -> str:
    return f'<details class="minifold"><summary>How to watch one in CS2</summary><p class="small">{escape(CLIP_HOW)}</p></details>'


CLIP_HOW = ("To find one: download the game's replay in CS2 (Watch, then Your Matches), open it, "
            "then open the console and type the Replay command shown. Time is how far into the round "
            "the first kill came, and playback starts "
            "about 5 seconds before the first kill. Shift and F2 opens the replay controls. Valve only keeps "
            "replays for a limited time, so record clips soon after the game.")


def _clip_when(c: dict) -> str:
    return c["clock"] if c["clock"] else "not saved"


def _clip_tick(c: dict) -> str:
    return f'<code>demo_gototick {c["tick"]}</code>' if c["tick"] is not None else "n/a"


def _clips_match_html(match: Match, roster: list[dict]) -> str:
    """Match page: every MOD player's highlight-worthy rounds, with where to find them in the replay."""
    rows = []
    for p in roster:
        for c in clips.moments(match, p.get("steamids", [p["steamid"]])):
            rows.append((c["round"], [_name_cell(p["name"], p["slug"], "../"), f'{c["round"]} ({c["side"]})',
                                      _clip_when(c), escape(c["what"]), _clip_tick(c)]))
    if not rows:
        return ""
    rows.sort(key=lambda r: r[0])
    return ("<section><h2>Clip moments</h2><p>Rounds worth a look for a highlight video, found in the demo: "
            "big multi-kills, clutches won, quick kills and the flashy ones (wallbangs, kills through smoke, "
            "no-scopes and so on).</p>" + _clip_how()
            + _table(["Player", "Round", "Time", "What happened", "Replay"], [r for _, r in rows], "cliptable") + "</section>")


def _clips_player_html(player: dict, matches: list[Match]) -> str:
    """Player page: his best highlight moments across all games."""
    top = clips.best(matches, player.get("steamids", [player["steamid"]]), n=10)
    if not top:
        return ""
    rows = [[f'<a href="../matches/{m.match_id}.html">{escape(match_label(m))}</a>',
             f'{c["round"]} ({c["side"]})', _clip_when(c), escape(c["what"]), _clip_tick(c)]
            for m, c in top]
    return ("<section><h2>Clip moments</h2><p>His best rounds for a highlight video, across all his games, "
            "biggest first.</p>" + _clip_how()
            + _table(["Match", "Round", "Time", "What happened", "Replay"], rows, "cliptable") + "</section>")


def _player_card_html(player: dict, matches: list[Match], t: dict, kd) -> str:
    """Player page: headline numbers, like the card at the top of a stats site."""
    ids = player.get("steamids", [player["steamid"]])
    played = [m for m in matches if player_rows(m, ids) is not None]
    wins = sum(1 for m in played if m.summary["score"]["result"] == "win")
    hist = [v for v in (insights.premier_in(m, [player["steamid"]]) for m in played) if v]
    now, best = (hist[-1], max(hist)) if hist else (None, None)
    tiles = []
    if now:
        tiles.append((f"{now:,}", f"Premier now, best {best:,}"))
    if played:
        tiles.append((f"{100 * wins / len(played):.0f}%", f"Win rate, {wins} of {len(played)} games"))
    pos = sum(1 for m in played if (lambda d: d["kills"] > d["deaths"])(player_rows(m, ids)))
    tiles.append((_fmt(kd), f"K/D, positive in {pos} of {len(played)} games"))
    tiles.append((_fmt(t["kast_pct"], "%"), "KAST"))
    return ('<section class="tiles hometiles pcard">' + "".join(
        f'<div class="tile"><span class="big">{big}</span><span>{escape(small)}</span></div>' for big, small in tiles)
        + "</section>")


def _top_stats_html(player: dict, matches: list[Match]) -> str:
    """Player page: his best measures against everyone in his games."""
    stats = [d for d in reportcard.top_stats(matches, player.get("steamids", [player["steamid"]]), n=5)
             if d["pct"] > 50]
    if not stats:
        return ""
    cards = "".join(
        f'<div class="topstat"><div class="tshead"><b>#{i}</b><span>{escape(d["area"])}</span></div>'
        f'<div class="tsbody"><div><p class="tslabel">{escape(d["label"])}'
        f'{"" if d["higher"] else " (fewer is better)"}</p>'
        f'<p class="tsval">{escape(d["mine"])}</p>'
        f'<p class="small">Better than {d["pct"]:.0f}% of players in his games</p></div>'
        f'<div class="tsavg"><b>{escape(d["avg"])}</b><span>Average player</span></div></div></div>'
        for i, d in enumerate(stats, 1))
    return ("<section><h2>Top stats</h2><p>His best numbers against everyone in the server, both teams, "
            "across his games. \"Better than\" is the share of the other players he beat on that number, "
            "averaged over his games.</p>"
            f'<div class="topstats">{cards}</div></section>')


def _rank_history_html(player: dict, matches: list[Match]) -> str:
    """Player page: his Premier rating after each game that recorded it (main account)."""
    pts = []
    for i, m in enumerate(matches, 1):
        v = insights.premier_in(m, [player["steamid"]])
        if v:
            pts.append((f"Match {i}: {map_label(m.map)}", v))
    if len(pts) < 2:
        return ""
    goal = 20000
    try:
        goal = json.loads((Path(__file__).parent / "goals.json").read_text(encoding="utf-8"))["each_player"]
    except (OSError, KeyError, ValueError):
        pass
    best = max(v for _, v in pts)
    return ("<section><h2>Rank history</h2>"
            f"<p>After each game, main account only. Best: {best:,}. Dashed line: the goal of {goal:,}.</p>"
            + charts.trend_chart(pts, f'{player["name"]} Premier rating', goal=goal,
                                 y_min=max(0, (min(min(v for _, v in pts), goal) - 1000) // 2000 * 2000),
                                 y_max=(max(best, goal) + 1000) // 2000 * 2000 + 2000)
            + "</section>")


def _lobby_html(player: dict, matches: list[Match]) -> str:
    """Player page: how strong his lobbies were, and how he played in the tougher and easier half."""
    ids = player.get("steamids", [player["steamid"]])
    games = []
    for m in matches:
        d = player_rows(m, ids)
        lob = insights.lobby_strength(m)
        if d is None or not lob:
            continue
        pl = insights.server_placings(m).get(d["steamid"])
        games.append((lob, d, pl))
    if len(games) < 4:
        return ""
    avg = lambda xs: sum(xs) / len(xs)
    every, ours, theirs = (round(avg([g[0][k] for g in games if g[0][k]])) for k in ("all", "mod", "opp"))
    now = insights.latest_premier(matches, [player["steamid"]])[0]
    gap = (f" His own rating ({now:,}) is {abs(now - every):,} {'above' if now >= every else 'below'} that."
           if now else "")
    ranked = sorted(games, key=lambda g: g[0]["all"])
    half = len(ranked) // 2
    easy, hard = ranked[:half], ranked[-half:]

    def line(gs):
        rts = [g[2]["rating"] for g in gs if g[2]]
        return [f'{round(avg([g[0]["all"] for g in gs])):,}', len(gs),
                _fmt(round(avg([g[1]["adr"] for g in gs]), 1)),
                _fmt(round(avg(rts), 2) if rts else None),
                _fmt(round(avg([g[1]["kast_pct"] for g in gs]), 1), "%")]
    return ("<section><h2>Lobby strength</h2>"
            f"<p>The average Premier rating of everyone in his servers was <b>{every:,}</b> "
            f"(our side {ours:,}, opponents {theirs:,}), across the {len(games)} games where enough players "
            f"were rated.{gap}</p>"
            "<p>His games split into the easier and the tougher half by that lobby average:</p>"
            + _table(["Lobbies", "Lobby average", "Games", "ADR", "Rating 1.0", "KAST"],
                     [["Easier half"] + line(easy), ["Tougher half"] + line(hard)])
            + _sample_note(half, "games in each half")
            + "</section>")


# A gap this big or more fills one half of the strength bar (the biggest seen so far is about 4,500).
BAR_FULL_GAP = 3000


def map_bg(map_name: str) -> str | None:
    """The map's first background picture in assets/bg (dust2's are numbered), or None."""
    short = map_name.removeprefix("de_")
    for name in (f"{short}.jpg", f"{short}_1.jpg"):
        if (Path(__file__).resolve().parent / "assets" / "bg" / name).exists():
            return name
    return None


def _mapbg_open(cls: str, map_name: str, base: str) -> str:
    """A section with a faded picture of the map behind it when we have one (Treb, 24 Dec 2026).
    Used by the match page header and the home page's Latest match card."""
    bg = map_bg(map_name)
    if not bg:
        return f'<section class="{cls}">'
    # A real layer with the address on the page itself: a url() passed through a CSS variable is
    # read from the stylesheet's folder in some browsers and the page's in others.
    return (f'<section class="{cls} hasmapbg"><span class="mapbg" aria-hidden="true" '
            f'style="background-image: url(\'{base}assets/bg/{bg}\')"></span>')


def _matchhead_open(match: Match) -> str:
    return _mapbg_open("matchhead", match.map, "../")


def _strength_bar(lob: dict, prediction: dict | None = None) -> str:
    """Match header: MOD's average Premier against the opponents', as a bar that fills from
    the middle towards the stronger team. Falls back to one line if a side had nobody rated."""
    if not lob["mod"] or not lob["opp"]:
        return (f'<p>Average Premier going in: {lob["all"]:,} '
                f'({lob["rated"]} of 10 rated).</p>')
    gap = lob["opp"] - lob["mod"]
    pct = min(abs(gap) / BAR_FULL_GAP, 1) * 50
    side = "opp" if gap > 0 else "mod"
    cap = ("Level" if gap == 0 else
           f'{"Opponents" if gap > 0 else "MOD"} {abs(gap):,} higher')
    rated = "" if lob["rated"] == 10 else f' ({lob["rated"]} of 10 rated)'
    label = (f'Average Premier going in: MOD {lob["mod"]:,}, opponents {lob["opp"]:,}. '
             f'{cap}.{rated}')
    return (f'<div class="vsbar" role="img" aria-label="{label}" title="{label}">'
            f'<div class="vsrow"><span>MOD <b>{lob["mod"]:,}</b></span>'
            f'<span class="vstitle">Average Premier</span>'
            f'<span><b>{lob["opp"]:,}</b> Opponents</span></div>'
            f'<div class="vstrack"><span class="vsfill {side}" style="width:{pct:.0f}%"></span>'
            f'<i class="vsmid"></i></div>'
            f'<div class="vscap">{cap}{rated}</div>' + _chance_html(prediction) + '</div>')


def _chance_html(pred: dict | None) -> str:
    """Under the strength bar: MOD's chance of winning going in (winpredict), and a tag
    when the result went the other way."""
    if not pred:
        return ""
    tag = (f' <span class="upset {"win" if pred["tag"] == "Upset" else "loss"}">{pred["tag"]}</span>'
           if pred["tag"] else "")
    how = (f'Learned from how MOD did against stronger and weaker teams in its other '
           f'{pred["games"]} rated games, never this one. A guide only.')
    return (f'<div class="vschance" title="{how}">Chance of a MOD win going in: '
            f'<b>{pred["pct"]}%</b>{tag}</div>')


def _prem_cell(m: Match, ids) -> str:
    """Match table: Premier gained or lost that game, with the lobby average under it."""
    ch = insights.premier_change(m, ids)
    lob = insights.lobby_strength(m)
    top = ("n/a" if ch is None else
           f'<span class="grade {"strong" if ch > 0 else "weak" if ch < 0 else "avg"}">'
           f'{"up " + format(ch, ",") if ch > 0 else "down " + format(-ch, ",") if ch < 0 else "no change"}</span>')
    return top + (f'<br><span class="small">lobby {lob["all"]:,}</span>' if lob else "")

def _solo_note(m: Match, ids) -> str:
    """Notes for a solo or FACEIT game, built from its numbers in the same style as the match log."""
    d = player_rows(m, ids)
    if d is None:
        return ""
    bits = []
    pl = insights.server_placings(m).get(d["steamid"])
    if pl:
        bits.append(f'Rating {pl["rating"]:.2f} ({place_text(pl)})')
    mk = ", ".join(f"{n}x {k[0]}k" for k, n in sorted((d.get("multi_kills") or {}).items(), reverse=True)
                   if n and k != "2k")
    if mk:
        bits.append(f"multi-kills: {mk}")
    won = [f'1v{c["vs"]}' for c in d.get("clutches", []) if c.get("won")]
    if won:
        bits.append("clutches won: " + ", ".join(won))
    bits.append(f'{d["opening_wins"]}-{d["opening_losses"]} openings')
    u = d.get("utility") or {}
    if "enemies_flashed" in u:
        bits.append(f'{u["enemies_flashed"]} enemies / {u.get("teammates_flashed", 0)} team flashed')
    sides = d.get("by_side") or {}
    if "T" in sides and "CT" in sides:
        bits.append(f'T {sides["T"]["adr"]:.1f} / CT {sides["CT"]["adr"]:.1f} ADR')
    return matchlog.plain("; ".join(bits))


# Steam profiles, by player (Treb, 22 Dec 2026).
STEAM = {
    "sandz": "https://steamcommunity.com/id/sandz/",
    "sy": "https://steamcommunity.com/id/Spk1991/",
    "rosso": "https://steamcommunity.com/profiles/76561197972387400/",
    "dp": "https://steamcommunity.com/id/painedadj91/",
    "treb": "https://steamcommunity.com/id/trebster/",
}

# FACEIT profiles, by player (Treb, 24 Dec 2026).
FACEIT = {
    "treb": "https://www.faceit.com/en/players/_Treb",
    "sandz": "https://www.faceit.com/en/players/Sandz",
    "dp": "https://www.faceit.com/en/players/dPaiNe-",
    "sy": "https://www.faceit.com/en/players/Sylocke",
    "rosso": "https://www.faceit.com/en/players/Rossodn",
}

# CS2Tracker profiles, by player (Treb, 24 Dec 2026).
CS2TRACKER = {
    "treb": "https://cs2tracker.gg/stats/trebster",
    "sy": "https://cs2tracker.gg/stats/Spk1991",
    "rosso": "https://cs2tracker.gg/stats/76561197972387400",
    "dp": "https://cs2tracker.gg/stats/painedadj91",
    "sandz": "https://cs2tracker.gg/stats/sandz",
}

# Leetify profiles, by player.
LEETIFY = {
    "sy": "https://leetify.com/app/profile/76561197961295544",
    "rosso": "https://leetify.com/app/profile/76561197972387400",
    "sandz": "https://leetify.com/app/profile/76561197961207897",
    "dp": "https://leetify.com/app/profile/76561197990464640",
    "treb": "https://leetify.com/app/profile/76561197976215376",
}


def render_player(player: dict, team_matches: list[Match], profile_md: str,
                  roster: list[dict] | None = None, solo: list[Match] | None = None,
                  blog_dir: Path = blog.BLOG_DIR) -> str:
    """His page covers every game he played: team games plus his own solo and FACEIT games
    (marked by type). Premier sections use team games only, the solo Premier games aside."""
    roster = roster or [player]
    ids = player.get("steamids", [player["steamid"]])
    matches = player_games(team_matches, solo or [], ids)
    t = player_totals(matches, ids)
    kd = round(t["kills"] / t["deaths"], 2) if t["deaths"] else None
    placings = [pl for m in matches for sid, pl in insights.server_placings(m).items() if sid in ids]
    career = insights.career_rating(matches, ids)
    avg_place = round(_finish(sum(pl["score"] for pl in placings) / len(placings)), 1) if placings else None
    totals = _table(
        ["Matches", "Rounds", "K / D / A", "K/D", "ADR", "KAST", "Rating 1.0", "Average finish (1st is best)",
         "HS", "Opening duels W-L", "Trade kills", "Deaths traded"],
        [[t["matches"], t["rounds"], f'{t["kills"]} / {t["deaths"]} / {t["assists"]}', _fmt(kd),
          _fmt(t["adr"]), _fmt(t["kast_pct"], "%"),
          _fmt(round(career, 2) if career is not None else None),
          _fmt(avg_place), _fmt(t["hs_pct"], "%"),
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
                fmt = lambda items: escape(", ".join(f"{_area(n)} ({c})" for n, c in items[:4])) or "n/a"
                prow.append([escape(map_label(mp)), side, fmt(d["setup"]), fmt(d["deaths"])])
        pos_html = ("<section><h2>Positions</h2><p>Where he was 20 seconds after the buy time ended, "
                    "and where he died, with the number of rounds in brackets. Games from 16 December 2026 on.</p>"
                    + _table(["Map", "Side", "Spot at 20s", "Died at"], prow) + "</section>")
    adr_pts, kast_pts, place_pts, overall_pts, log_rows, log_games = [], [], [], [], [], []
    overall_cols, solo_notes = [], []
    for m in matches:
        d = player_rows(m, ids)
        if d is None:
            continue
        short = map_label(m.map)
        tag = match_label(m)
        adr_pts.append((tag, d["adr"]))
        kast_pts.append((tag, d["kast_pct"]))
        pl = insights.server_placings(m).get(d["steamid"])
        place_pts.append((tag, pl["rank"] if pl else None))
        ov = reportcard.overall(reportcard.match_card(m, ids))
        overall_pts.append((tag, round(ov, 1) if ov is not None else None))
        overall_cols.append(charts.TYPE_COLOURS[match_type(m, roster)])
        s = m.summary["score"]
        solo_notes.append(_solo_note(m, ids) if m.is_solo else "")
        # The match log in his profile covers team games only: solo games never take a note.
        log_games.append(("", "") if m.is_solo else (short.lower(), f'{s["my_team"]}-{s["opponents"]}'))
        log_rows.append([
            f'<a href="../matches/{m.match_id}.html">{escape(tag)}</a>'
            f'<br><span class="small">{_when(m)}</span> {_type_badge(m, roster)}',
            f'{s["my_team"]}-{s["opponents"]} {_result_badge(m)}',
            f'{d["kills"]}-{d["deaths"]}', _fmt(d["adr"]), _fmt(d["kast_pct"], "%"),
            _fmt(pl["rating"] if pl else None), place_text(pl) if pl else "n/a",
            _prem_cell(m, ids),
            f'<span class="grade {_cls(ov)}">{ov:.1f}</span>' if ov is not None else "n/a"])
    body = (
        f'<div class="hero player-{player["slug"]}">{_player_logo(player["slug"], "../", "herologo")}'
        f'<div><h1>{escape(player["name"])}{_flag_html(player["slug"], "../")}</h1><p>MOD player profile</p></div></div>'
        # The overview stays open; everything else starts closed, a tap away.
        + octagon.section_html(player, matches, team_matches, roster, LEETIFY.get(player["slug"]),
                               STEAM.get(player["slug"]), FACEIT.get(player["slug"]),
                               CS2TRACKER.get(player["slug"]))
        + rolefire.section_html(player, matches, team_matches, roster)
        # His own About section and posts, written by him and approved by Treb.
        + blog.profile_html(player, "../", blog_dir, _fold)
        + _player_card_html(player, matches, t, kd)
        + _start_here_html(player, matches, roster)
        + _form_html(matches, ids)
        + _rank_history_html(player, team_matches)
        + '<p class="small foldnote">More below: tap a heading to open it.</p>'
        + _fold('<section class="prose"><h2>Coach\'s notes</h2>' + _ai_note()
        + render_markdown(_cross_match_scrub(public_sections(profile_md), team_matches + list(solo or []), roster))
        + "</section>")
        + _group("Strengths and how to improve", [
            _top_stats_html(player, matches), _career_card_html(matches, ids),
            clubhouse.player_section(player, team_matches, roster)])
        + _group(f"All the numbers ({t['matches']} games)", [
            f'<section><h2>Totals</h2>{totals}</section>', _by_type_html(player, matches, roster),
            "<section><h2>When it matters</h2>" + matters + "</section>", _more_numbers_html(matches, ids),
            _lobby_html(player, team_matches)])
        + _fold('<section><h2>Match by match charts</h2><div class="charts"><div><h3>Overall score by match</h3>'
        + charts.trend_chart(overall_pts, f'{player["name"]} overall score', y_max=10, color=charts.ACCENT,
                             trend=True, point_colours=overall_cols)
        + _trend_note(overall_pts) + _type_key_html(player, matches, roster)
        + "</div><div><h3>Server placing by match (1st at the top)</h3>"
        + charts.trend_chart(place_pts, f'{player["name"]} server placing', y_max=10, y_min=1, invert=True, color=charts.ACCENT)
        + "</div><div><h3>ADR by match</h3>"
        + charts.trend_chart(adr_pts, f'{player["name"]} ADR', color=charts.ACCENT)
        + "</div><div><h3>KAST % by match</h3>"
        + charts.trend_chart(kast_pts, f'{player["name"]} KAST %', y_max=100, color=charts.ACCENT)
        + '</div><p class="legend chartnote">Along the bottom: our match number'
        + (", or F for a FACEIT game and S for a solo game" if solo else "") + ". "
        "Hover or tap a point for the map and the figure.</p></div></section>")
        + _group("Positions and where he dies", [
            deathmaps.deathmaps_html(matches, ids, player["name"], "../"), pos_html])
        + _fold(_clips_player_html(player, matches))
        + _fold("<section><h2>Matches (newest first)</h2>"
        + "<p>Every game he played, with the notes from his match log.</p>"
        + _table(["Match", "Score", "K-D", "ADR", "KAST", "Rating 1.0", "Placing", "Premier", "Overall", "Notes"],
                 [row + [f'<span class="lognote">{escape(_cross_match_scrub(sn or n, team_matches + list(solo or []), roster))}</span>']
                  for row, n, sn in zip(log_rows, matchlog.notes_for(log_games, profile_md), solo_notes)][::-1])
        + "</section>")
    )
    return _shell(player["name"], body, roster, "../",
                  f"{player['name']}'s CS2 stats for MOD across {t['matches']} games: report card, form, charts and reviews.",
                  bg=PLAYER_BG.get(player.get("slug", "")))



def _trend_note(points: list) -> str:
    """Plain words for the dashed trend line on the overall score chart."""
    fit = charts.trend_fit(points)
    if not fit:
        return ""
    a, b = round(fit[0], 1), round(fit[1], 1)
    diff = b - a
    if abs(diff) < 0.3:
        way = "about level"
    elif diff > 0:
        way = f"going up, by {diff:.1f}"
    else:
        way = f"going down, by {-diff:.1f}"
    return (f'<p class="legend chartnote">Dashed line: the trend across all his games, the straight line that best fits all his scores. '
            f"It runs from {a:.1f} at his first game to {b:.1f} at his latest, so his overall score is {way}.</p>")

def _scoreboard(m: Match, side: str, sids: set[str], slugs: dict[str, str] | None = None) -> str:
    placings = insights.server_placings(m)
    rows = []
    for p in m.summary["scoreboard"][side]:
        pl = placings.get(p["steamid"])
        rows.append([_name_cell(display_name(m, p, sids), (slugs or {}).get(p["steamid"]), "../"), p["kills"], p["deaths"], p["assists"],
                     _fmt(p["adr"]), _fmt(p["kast_pct"], "%"),
                     f'{p["opening_wins"]}-{p["opening_losses"]}',
                     _fmt(pl["rating"] if pl else None), place_text(pl) if pl else "n/a"])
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


def _count_phrase(n: int, word: str, plural: str | None = None) -> str:
    return f"{n} {word if n == 1 else (plural or word + 's')}"


def _player_breakdown_box(match: Match, p: dict, view: str | None = None) -> str:
    """One MOD player's game in plain facts from the demo: no opinions, no opponent names."""
    ids = p.get("steamids", [p["steamid"]])
    d = player_rows(match, ids)
    if d is None:
        return ""
    card = reportcard.match_card(match, ids)
    ov = reportcard.overall(card)
    pl = insights.server_placings(match).get(d["steamid"])
    head = (f'<div class="areahead">{_name_cell(p["name"], p["slug"], "../")}'
            + (_grade(ov) if ov is not None else "") + "</div>")
    line = (f'<p><b>{d["kills"]}-{d["deaths"]}</b>, {_fmt(d["adr"])} ADR, {_fmt(d["kast_pct"], "%")} KAST'
            + (f', Rating 1.0 {pl["rating"]:.2f} ({place_text(pl)} in the server)' if pl else "") + ".</p>")
    facts = []
    ow, ol = d.get("opening_wins", 0), d.get("opening_losses", 0)
    if ow or ol:
        facts.append(f"Opening duels: won {ow}, lost {ol}.")
    mk = d.get("multi_kills") or {}
    big = [(_count_phrase(mk.get(k, 0), f"{w}-kill round")) for k, w in (("5k", "five"), ("4k", "four"), ("3k", "three"))
           if mk.get(k, 0)]
    if big:
        facts.append("Multi-kills: " + ", ".join(big) + ".")
    cl = d.get("clutches") or []
    if cl:
        won = sum(bool(c.get("won")) for c in cl)
        facts.append(f"Clutches: won {won} of {len(cl)}.")
    tk, td, deaths = d.get("trade_kills", 0), d.get("traded_deaths", 0), d.get("deaths", 0)
    facts.append(f"Trades: {_count_phrase(tk, 'trade kill')}; {td} of his {deaths} deaths were traded.")
    u = d.get("utility") or {}
    if u.get("flashes_thrown"):
        facts.append(f'Utility: {_count_phrase(u["flashes_thrown"], "flash", "flashes")} '
                     f'({_count_phrase(u.get("enemies_flashed", 0), "enemy", "enemies")} and '
                     f'{_count_phrase(u.get("teammates_flashed", 0), "teammate")} blinded), '
                     f'{u.get("utility_damage", 0)} grenade damage.')
    elif u.get("utility_damage"):
        facts.append(f'Utility: no flashes, {u["utility_damage"]} grenade damage.')
    else:
        facts.append("Utility: no flashes or grenade damage.")
    early = d.get("deaths_in_first_30s", 0)
    if deaths:
        facts.append(f"Early deaths: {early} of {deaths} in the first 30 seconds of a round.")
    bp, bd = d.get("bomb_plants", 0), d.get("bomb_defuses", 0)
    if bp or bd:
        facts.append("Bomb: " + ", ".join(x for x in [_count_phrase(bp, "plant") if bp else "",
                                                       _count_phrase(bd, "defuse") if bd else ""] if x) + ".")
    best = ""
    if card:
        b, w = reportcard.strengths_and_work_ons(card)
        if b:
            best = (f'<p class="tip"><b>Best areas:</b> {escape(" and ".join(b))}. '
                    f'<b>Weakest:</b> {escape(" and ".join(w))}.</p>')
    cls = _cls(ov) if ov is not None else "avg"
    callers = f'<p class="callers"><b>Caller\'s view:</b> {escape(view)}</p>' if view else ""
    return (f'<div class="areabox pbox {cls}">{head}{line}<ul class="facts">'
            + "".join(f"<li>{escape(f)}</li>" for f in facts) + f"</ul>{best}{callers}</div>")


def _player_breakdowns_html(match: Match, roster: list[dict], views: dict | None = None) -> str:
    """views: the caller's view lines for this game from match_notes.json, keyed by player
    slug, plus "team" for the whole side. Games reviewed before 2026-12-16 have none."""
    views = views or {}
    def score(p: dict) -> float:
        ov = reportcard.overall(reportcard.match_card(match, p.get("steamids", [p["steamid"]])))
        return -1 if ov is None else ov
    # Best overall score first, the same score as the grade on each box; ties keep roster order.
    ordered = sorted(roster, key=lambda p: -score(p))
    boxes = [_player_breakdown_box(match, p, views.get(p["slug"])) for p in ordered]
    boxes = [b for b in boxes if b]
    if not boxes:
        return ""
    team = (f'<p class="callers teamview"><b>Caller\'s view:</b> {escape(views["team"])}</p>'
            if views.get("team") else "")
    return ("<section><h2>Player breakdowns</h2><p>Each player's game, straight from the demo. "
            "The grade is his overall report card score for this game, best first.</p>"
            + (_ai_note() if views else "") + team
            + '<div class="areagrid pgrid">' + "".join(boxes) + "</div></section>")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def split_player_sections(md: str) -> tuple[str, dict[str, str]]:
    """Take the "## Player by player" section out of a review: returns the rest of the
    review and each "### <name>" sub-section keyed by the normalised name."""
    m = re.search(r"^## Player by player.*?(?=^## |\Z)", md, flags=re.M | re.S)
    if not m:
        return md, {}
    block = m.group(0)
    rest = md[:m.start()] + md[m.end():]
    parts = {}
    for sec in re.split(r"^(?=### )", block, flags=re.M)[1:]:
        head, _, body = sec.partition("\n")
        parts[_norm(head[4:])] = body.strip()
    return rest, parts


def _review_html(match: Match, roster: list[dict], review_md: str | None, scrub) -> tuple[str, str]:
    """The written review: the team part open, then one tab per MOD player who played.
    Old reviews (before 2026-12-16) are TREB's own, so they become his tab."""
    if not review_md:
        return "", ""
    rest, parts = split_player_sections(public_sections(review_md))
    # A team review has a section for each player, TREB included. Very old reviews were his alone.
    team_review = "## Caller's view" in rest or "treb" in parts or match.is_solo
    played = [p for p in roster if player_rows(match, p.get("steamids", [p["steamid"]])) is not None]
    tabs = []
    for p in played:
        md = parts.get(_norm(p["name"])) or parts.get(_norm(p["slug"]))
        if md is None and p["slug"] == "treb" and not team_review:
            md = rest
        tabs.append((p, md))
    if not any(md for _p, md in tabs):
        return "", ""
    # The review's own title repeats the page header, so it's left out.
    top = (f'<section class="prose review"><h2>Match review</h2>{_ai_note()}'
           + re.sub(r"<h1>.*?</h1>", "", render_markdown(scrub(rest)), count=1, flags=re.S)
           + "</section>") if team_review else ""
    first = next(i for i, (_p, md) in enumerate(tabs) if md)
    inputs, labels, panels, css = [], [], [], []
    for i, (p, md) in enumerate(tabs):
        tid = f"rt-{p['slug']}"
        inputs.append(f'<input type="radio" name="reviewtabs" id="{tid}" class="tabradio"'
                      f'{" checked" if i == first else ""}>')
        labels.append(f'<label for="{tid}" class="tablabel">'
                      f'{_player_logo(p["slug"], "../", "namelogo", small=True)}{escape(p["name"])}</label>')
        content = (render_markdown(scrub(md)) if md else
                   "<p>No full review written for him in this game. His numbers are under Player numbers below.</p>")
        panels.append(f'<div class="tabpanel p-{p["slug"]}">{content}</div>')
        css.append(f"#{tid}:checked ~ .tabpanels .p-{p['slug']} {{ display: block; }}"
                   f" #{tid}:checked ~ .tablabels label[for={tid}] {{ color: #FFFFFF; border-color: var(--cyan);"
                   f" background: rgba(47, 216, 240, .12); }}")
    return top, ('<section class="prose review"><h2>Player reviews</h2>'
            + ("" if team_review else _ai_note())
            + f"<style>{' '.join(css)}</style><div class=\"tabs\">" + "".join(inputs)
            + '<div class="tablabels">' + "".join(labels) + "</div>"
            + '<div class="tabpanels">' + "".join(panels) + "</div></div></section>")


def render_match(match: Match, roster: list[dict], review_md: str | None,
                 number: int | None = None, other_opponents: set[str] | None = None,
                 other_stand_ins: set[str] | None = None, notes: dict | None = None,
                 prediction: dict | None = None) -> str:
    notes = notes or {}
    s = match.summary
    sids = roster_sid_names(roster)
    opp = opponent_map(match)
    names = dict(opp)
    for p in s["scoreboard"]["my_team"]:
        names[p["name"]] = display_name(match, p, sids)
    sc, hs = s["score"], s["half_score"]
    title = f'{map_label(match.map)} {sc["my_team"]}-{sc["opponents"]}'
    owner = next((p for p in roster if p["slug"] == match.owner), None) if match.is_solo else None
    side = f"{owner['name']}'s team" if owner else "MOD"
    if owner:
        prefix = f"{owner['name']}'s {match_label(match).split(':')[0]}: "
    else:
        prefix = "Match " + str(number) + ": " if number else ""
    head = (
        _matchhead_open(match) + f'{_map_visual(match.map, "mapimg", "../", _available_maps())}'
        f'<div><h1>{escape(prefix)}{escape(title)} '
        f'{_result_badge(match)} {_type_badge(match, roster)}</h1>'
        + (f'<p>A game {escape(owner["name"])} played without the team. It counts on his own page only, '
           'never in MOD\'s numbers. Everyone else in the server is kept anonymous.</p>' if owner else "")
        + f'<p>{side} started on {escape(s["started_as"])}. Halves: '
        f'{hs["first_half"][0]}-{hs["first_half"][1]}, {hs["second_half"][0]}-{hs["second_half"][1]}.</p>'
        + closeness.note_html(match)
    )
    if not match.is_solo:  # only MOD players can win it, so it means nothing in a solo game
        head += (f'<p class="motm" title="{escape(MOTM_RULE)}">Man of the match: '
                 f'<strong>{_motm_text(match, sids)}</strong></p>')
    if not match.is_solo:
        head += f"<p>Caller: {escape(caller_text(notes.get(match.match_id)))}.</p>"
    lob = insights.lobby_strength(match)
    if lob:
        head += _strength_bar(lob, prediction)
    if s.get("disconnects"):
        dc = ", ".join(f'{escape(names.get(d["player"], "a player"))} (round {d["round"]})'
                       for d in s["disconnects"])
        head += f"<p>Disconnects: {dc}.</p>"
    head += '</div><img src="../assets/logo.png" alt="MOD team logo" class="matchlogo"></section>'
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
    review_top, review_players = _review_html(match, roster, review_md, lambda md: scrub_text(md, replacements))
    body = (
        head
        + "<section><h2>Rounds</h2>" + charts.round_strip(s["rounds"])
        + '<p class="legend">'
        + "".join(f'<span class="key"><span class="cell {c}"></span> {lab}</span>'
                  for c, lab in [("t won", "T won"), ("t lost", "T lost"),
                                 ("ct won", "CT won"), ("ct lost", "CT lost")])
        + '<span>Tap or hover a round for the buys.</span></p></section>'
        # The story first: the review, then the scoreboards and each player's review. The rest is a tap away.
        + review_top
        + f"<section><h2>{escape(side)}</h2>" + _scoreboard(match, "my_team", sids, _slugs_by_sid(roster))
        + "<h2>Opponents</h2>" + _scoreboard(match, "opponents", sids)
        + '<p class="legend">Rating 1.0: about 1.00 is average. Placing: where that rating finished in the server, 1st of 10 is best.</p>'
        + rating_explainer(_match_example(match, sids)) + '</section>'
        + review_players
        + '<p class="small foldnote">More below: tap a heading to open it.</p>'
        + _group("Player numbers", [
            _player_breakdowns_html(match, roster, (notes.get(match.match_id) or {}).get("callers_view")),
            _match_cards_html(match, roster)])
        + _fold("<section><h2>Team stats this match</h2>"
        + _table(["Measure", "Rounds won"],
                 [[r[0].replace("MOD's", "his team's").replace("MOD ", "his team ") if owner else r[0], *r[1:]]
                  for r in _team_stats_rows([match], notes)]) + "</section>")
        + _fold(_clips_match_html(match, roster))
        + _fold(f"<section><h2>Round by round</h2>{details}</section>")
    )
    sc = match.summary["score"]
    return _shell(title, body, roster, "../",
                  f"MOD {sc['my_team']}-{sc['opponents']} on {map_label(match.map)} "
                  f"({'won' if sc['result'] == 'win' else 'lost'}). Scoreboard, rounds and player breakdowns.",
                  )


# Sections of a profile kept off the public page: the running match log (the page
# builds its own from the demos), open questions and private notes.
PRIVATE_SECTIONS = ("Match log", "Open questions", "Private notes", "Identity")


def public_sections(md: str) -> str:
    """The markdown without its private sections (matched by the start of the heading)."""
    parts = re.split(r"\n(?=## )", md)
    return "\n".join(s for s in parts
                     if not any(s.startswith(f"## {name}") for name in PRIVATE_SECTIONS))


def render_changelog(changelog_md: str, matches: list[Match], roster: list[dict]) -> str:
    """Patch notes for the team: what changed on the site and why."""
    md = _cross_match_scrub(changelog_md, matches, roster)
    head, sep, rest = md.partition("\n## ")
    head = re.sub(r"^# .*\n", "", head, count=1)
    body = (pagehead.page_head("What's new", "new", render_markdown(head))
            + '<section class="prose">' + render_markdown(sep.lstrip("\n") + rest) + "</section>")
    return _shell("What's new", body, roster, "")


def _short_name(name: str) -> str:
    """'Sy \u272a' -> 'Sy': the badge stays on player pages, not in running text."""
    return name.replace("\u272a", "").strip()


def _spots_md(matches: list[Match], mp: str, side: str, roster: list[dict]) -> str:
    """The Caller page's "where we stand now" list, worked out from the demos at build time."""
    sp = insights.spots(matches, mp, side, roster)
    if not sp["players"]:
        return ""
    lines = []
    if sp["games_with_positions"] < sp["games"]:
        lines.append(f"Positions were recorded in {sp['games_with_positions']} of the {sp['games']} games.")
    a, b = sp["plants"]["A"], sp["plants"]["B"]
    if a[1] or b[1]:
        who = "They" if side == "CT" else "We"
        lines.append(f"{who} planted at A {a[1]} times (we won {a[0]}) and at B {b[1]} times (we won {b[0]}).")
    bullets = []
    for pl in sp["players"]:
        name = _short_name(pl["name"])
        top = pl["spots"][0]
        if pl["rounds"] < 3:
            continue
        if top["rounds"] < 4:
            used = [f"{playbook.place_label(s['place'])} (won {s['won']} of {s['rounds']})" for s in pl["spots"][:3]]
            listed = ", ".join(used[:-1]) + " and " + used[-1] if len(used) > 1 else used[0]
            bullets.append(f"- **{name}:** no set spot. His most used were {listed}.")
            continue
        text = f"- **{name}, {playbook.place_label(top['place'])}:** won {top['won']} of {top['rounds']}"
        if top["early"] >= 2:
            text += ", died early twice" if top["early"] == 2 else f", died early {top['early']} times"
        elif top["early"] == 0 and top["rounds"] >= 8:
            text += ", never died early"
        if top["rounds"] >= 5 and top["kills"] >= top["rounds"]:
            text += f", with {top['kills']} kills"
        text += "."
        nxt = next((s for s in pl["spots"][1:] if s["rounds"] >= 4), None)
        if nxt:
            text += f" From {playbook.place_label(nxt['place'])} he won {nxt['won']} of {nxt['rounds']}."
        bullets.append(text)
    return "\n\n".join(lines + ["\n".join(bullets)]) + "\n"


_CALLS_AFTER = re.compile(r"<!--\s*calls after (\d+) games?\s*-->\n?")


def _calls_age_note(body: str, games: int) -> str:
    """A note when a map's written calls are older than its numbers."""
    m = _CALLS_AFTER.search(body)
    if not m or games <= int(m.group(1)):
        return ""
    since = games - int(m.group(1))
    return (f'<p class="small samplenote">The lists below are worked out from every game. The calls were '
            f"written after {m.group(1)} games here, and {since} more {'has' if since == 1 else 'have'} "
            "been played since, so check them against the newer numbers.</p>")


def render_clubhouse(matches: list[Match], roster: list[dict]) -> str:
    """Clubhouse Stats: the five of us compared measure by measure, with what each one says."""
    return _shell("Clubhouse Stats", clubhouse.body(matches, roster) + _ai_note(), roster, "",
                  desc="The five of us compared side by side, measure by measure, with what each one says about how we play.")


def _fold_caller_notes(html_: str) -> str:
    """On each map: the calls stay open; the numbers behind them and the after-game checks start
    closed, one tap away."""
    parts = re.split(r"(?=<h3>)", html_)
    out = []
    for part in parts:
        m_ = re.match(r"<h3>(.*?)</h3>", part, flags=re.S)
        if m_ and ("where we stand now" in m_.group(1).lower() or m_.group(1).lower().startswith("what to check")):
            head = m_.group(1)
            if "where we stand now" in head.lower():
                head = head.split(":")[0] + ": the numbers behind the call"
            out.append(f'<details class="toolfold"><summary><h3>{head}</h3></summary>{part[m_.end():]}</details>')
        else:
            out.append(part)
    # Put each side's call ahead of the folded numbers behind it.
    for i in range(len(out) - 1):
        if out[i].startswith('<details class="toolfold">') and "the numbers behind the call" in out[i] \
                and re.match(r"<h3>[^<]*: the call</h3>", out[i + 1]):
            out[i], out[i + 1] = out[i + 1], out[i]
    return "".join(out)


def render_caller(caller_md: str, matches: list[Match], roster: list[dict], replays: set[str] | None = None) -> str:
    """The AI caller's playbook: a tab per map with its numbers, setup boards and notes."""
    maps = {"Nuke": "de_nuke", "Cache": "de_cache", "Dust2": "de_dust2", "Inferno": "de_inferno",
            "Mirage": "de_mirage", "Ancient": "de_ancient", "Anubis": "de_anubis"}
    md = _cross_match_scrub(caller_md, matches, roster)
    parts = re.split(r"^## ", md, flags=re.M)
    intro, sections = parts[0], [p for p in parts[1:] if p.strip()]
    trends = insights.side_trends(matches)
    # Open on the map we played last, so the newest calls are the first thing you see.
    titles = [sec.partition("\n")[0].strip() for sec in sections]
    last_map = next((t for t, mp_ in maps.items() if matches and mp_ == matches[-1].map and t in titles), None)
    first = last_map or (titles[0] if titles else "")
    inputs, labels, panels, css = [], [], [], []
    for i, sec in enumerate(sections):
        title, _, body = sec.partition("\n")
        title = title.strip()
        mp = maps.get(title, "")
        slug = re.sub(r"[^a-z0-9]", "", title.lower())
        tid = f"ct-{slug}"
        games = [m for m in matches if m.map == mp]
        wins = sum(1 for m in games if m.summary["score"]["result"] == "win")
        drawn = sum(1 for m in games if m.summary["score"]["result"] == "draw")
        tr = trends.get(mp, {})
        def pct(side):
            w, n = tr.get(side, [0, 0])
            return f"{w} of {n}" if n else "n/a"
        stats = ('<div class="mapstats">'
                 f'<div><span>Games</span><b>{len(games)}</b></div>'
                 f'<div><span>Record</span><b>{wins} won, {len(games) - wins - drawn} lost{f", {drawn} drawn" if drawn else ""}</b></div>'
                 f'<div><span>CT rounds won</span><b>{pct("CT")}</b></div>'
                 f'<div><span>T rounds won</span><b>{pct("T")}</b></div></div>'
                 + _sample_note(len(games), "games on this map"))
        inputs.append(f'<input type="radio" name="callertabs" id="{tid}" class="tabradio"{" checked" if title == first else ""}>')
        logo = (mp or "").replace("de_", "")
        icon = (f'<img class="tabmap maplogo" src="assets/maplogos/{logo}.svg" alt="">'
                if mp and (MAPLOGO_DIR / f"{logo}.svg").exists()
                else f'<img class="tabmap" src="assets/maps/thumbs/{mp}.png" alt="">' if mp in _available_maps() else "")
        labels.append(f'<label for="{tid}" class="tablabel">{icon}{escape(title)}</label>')
        note = _calls_age_note(body, len(games))
        body = _CALLS_AFTER.sub("", body)
        if mp:
            body = re.sub(r"(?m)^(### (CT|T) side: where we stand now\n)",
                          lambda h: h.group(1) + "\n" + _spots_md(matches, mp, h.group(2), roster) + "\n", body)
        panels.append(f'<div class="tabpanel p-{slug}"><h2>{escape(title)}</h2>{stats}{note}'
                      + playbook.boards_html(mp, roster) + _fold_caller_notes(render_markdown(body))
                      + (callertools.panel_html(matches, mp, roster, replays or set()) if mp else "") + "</div>")
        css.append(f"#{tid}:checked ~ .tabpanels .p-{slug} {{ display: block; }}"
                   f" #{tid}:checked ~ .tablabels label[for={tid}] {{ color: #FFFFFF; border-color: var(--cyan);"
                   f" background: rgba(47, 216, 240, .12); }}")
    intro_html = re.sub(r"<h1>.*?</h1>", "", render_markdown(intro), count=1, flags=re.S)
    body = (pagehead.page_head("Caller", "caller", _ai_note() + intro_html) + '<section class="prose review">'
            + f"<style>{' '.join(css)}</style><div class=\"tabs\">" + "".join(inputs)
            + '<div class="tablabels">' + "".join(labels) + "</div>"
            + '<div class="tabpanels">' + "".join(panels) + "</div></div></section>")
    open_tab = ("<script>(function(){var t=document.getElementById(location.hash.slice(1));"
                "if(t&&t.classList.contains('tabradio')){t.checked=true;"
                "var l=document.querySelector('.tablabels');if(l){setTimeout(function(){l.scrollIntoView();},0);}}})();</script>")
    return _shell("Caller", body + playbook.ZOOM_SCRIPT + callertools.page_script(roster) + open_tab, roster, "")



def _md_section(md: str, heading: str) -> str:
    """The body of the "## heading" section of a markdown file, or ""."""
    m = re.search(rf"^## {re.escape(heading)}[^\n]*\n(.*?)(?=^## |\Z)", md, flags=re.M | re.S)
    return m.group(1).strip() if m else ""


def _caller_maps(caller_md: str) -> list[str]:
    """Map names that have their own section on the Caller page."""
    return [h.strip() for h in re.findall(r"^## (.+)$", caller_md, flags=re.M)]


def render_practice(matches: list[Match], roster: list[dict], team_md: str, caller_md: str) -> str:
    """One page to open before a practice: each player's focus, the team's list and the map plans."""
    focus = [(p, _latest_focus(p, matches, roster)) for p in roster]
    focus = [(p, got) for p, got in focus if got]
    # Most focuses come from the same review: name it once, and only on a card when it differs.
    common = Counter(got[1].match_id for _p, got in focus).most_common(1)[0][0] if focus else None
    common_n = next((got for _p, got in focus if got[1].match_id == common), None)
    cards = []
    for p, (n, m, text) in focus:
        cards.append(
            f'<div class="focuscard">{_player_logo(p["slug"], "", "chiplogo", small=True)}'
            f'<div><a class="fname" href="players/{p["slug"]}.html">{escape(p["name"])}</a>'
            f'{render_markdown(text)}'
            + (f'<p class="small">From <a href="matches/{m.match_id}.html">{escape(n)}</a></p>'
               if m.match_id != common else "") + "</div></div>")
    team = _md_section(public_sections(team_md), "What to work on as a team")
    latest = next((m for m in reversed(matches) if m.review_path), None)
    plan = (_md_section(public_sections(latest.review_path.read_text(encoding="utf-8")), "Practice plan")
            if latest else "")
    n_latest = matches.index(latest) + 1 if latest else 0
    maps = "".join(
        f'<a class="mapbtn" href="caller.html#ct-{re.sub(r"[^a-z0-9]", "", name.lower())}">{escape(name)}</a>'
        for name in _caller_maps(caller_md) if name.lower() in {map_label(m.map).lower() for m in matches})
    body = (
        pagehead.page_head("Practice", "practice",
                           _ai_note() + "<p>Everything to look at before a practice, updated with every game.</p>")
        + '<section><h2>Each player\'s practice focus</h2><p>From each player\'s latest review'
        + (f': <a href="matches/{common_n[1].match_id}.html">{escape(common_n[0])}</a>' if common_n else "")
        + ".</p>"
        + f'<div class="focuscards">{"".join(cards)}</div></section>'
        + (f'<section class="prose pwide"><h2>The team: what to work on</h2><p class="small">Across all {len(matches)} '
           "games, from the team profile.</p>"
           + render_markdown(_cross_match_scrub(team, matches, roster)) + "</section>" if team else "")
        + (f'<section class="prose pwide"><h2>From our latest game</h2><p class="small">The practice plan from '
           f'<a href="matches/{latest.match_id}.html">Match {n_latest}, {escape(map_label(latest.map))}</a>.</p>'
           + render_markdown(_cross_match_scrub(plan, matches, roster)) + "</section>" if plan else "")
        + ("<section><h2>Playing a map next?</h2><p>Open the caller's plan and playbook boards for it.</p>"
           f'<div class="mapbtns">{maps}</div></section>' if maps else "")
    )
    return _shell("Practice", body, roster, "", "What MOD is practising: each player's focus, the team list and the map plans.")


def playbook_spots(matches: list[Match], roster: list[dict], maps, last: int = 10) -> dict:
    """Map name -> {"games", "CT"/"T": [(name, spot, rounds there, rounds)]}: each player's most common spot
    20 seconds in, over our last few games on that map that have positions (Treb, 31 Dec 2026)."""
    out = {}
    for mp in maps:
        games = [m for m in matches if map_label(m.map) == mp]
        games = [m for m in games if insights.positions([m], [s for p in roster for s in p.get("steamids", [p["steamid"]])])][-last:]
        if not games:
            continue
        spot = {"games": len(games), "CT": [], "T": []}
        for p in roster:
            pos = insights.positions(games, p.get("steamids", [p["steamid"]])).get(games[0].map, {})
            for side in ("CT", "T"):
                setup = (pos.get(side) or {}).get("setup") or []
                if setup:
                    spot[side].append((p["name"], _area(setup[0][0]), setup[0][1], sum(c for _, c in setup)))
        out[mp] = spot
    return out


def render_playbook(roster: list[dict], boards: list[dict] | tuple = (), matches: list[Match] | None = None) -> str:
    """Team only: the plays we draw up, map by map (Treb, 24 Dec 2026)."""
    from . import playboards
    spots = playbook_spots(matches or [], roster, dict.fromkeys(b["map"] for b in boards))
    body = (pagehead.page_head("Playbook", "playbook", "<p>Our plays, drawn up map by map. Tap the page, swipe or use "
                               "the arrow keys to turn it. Tap a board to see it full size.</p>" if boards else "<p>Our plays, drawn up map by map.</p>")
            + (playboards.html(list(boards), roster, spots) if boards
               else "<section><h2>Nothing here yet</h2><p>The first plays are on their way.</p></section>"))
    return _shell("Playbook", body, roster, "", "MOD's plays, map by map.")


def render_help(roster: list[dict], matches: list[Match] | None = None) -> str:
    """Plain explanations of every number and label on the site."""
    defs = (matches[-1].summary.get("definitions") or {}) if matches else {}
    tw = f'{defs.get("trade_window_seconds", 5):g}'
    def dl(items):
        return "<dl class='glossary'>" + "".join(f"<dt>{escape(k)}</dt><dd>{v}</dd>" for k, v in items) + "</dl>"
    basics = [
        ("K-D and K/D", "Kills and deaths. K/D is kills divided by deaths, so above 1 means more kills than deaths."),
        ("ADR", "Average damage per round: all the damage you did to enemies, divided by the rounds you played."),
        ("KAST", "The share of rounds where you got a <b>K</b>ill, an <b>A</b>ssist, <b>S</b>urvived, or were "
                 "<b>T</b>raded. It shows how often you were useful to the round."),
        ("HS", "Headshot %: the share of your kills that were headshots."),
        ("Opening duel", "The first kill of the round. You win it if you get that kill, and lose it if you're "
                         "the first to die."),
        ("Trade kill", f"You kill the enemy who has just killed a teammate, within "
                       f"{tw} seconds."),
        ("Deaths traded", f"A teammate kills the enemy who killed you, within {tw} seconds."),
        ("Utility damage", "Damage done with grenades and molotovs."),
        ("Enemies flashed and teammates flashed", "How many enemies, and how many of our own players, your flashbangs blinded."),
        ("Died early", f"Killed in the first {insights.EARLY_DEATH_SECONDS} seconds of the round."),
        ("CT and T", "The two sides. CT defends the bomb sites, T plants the bomb. Each team plays both."),
    ]
    ratings = [
        ("Rating 1.0", "HLTV's published formula: kills, survival and multi-kill rounds per round. About 1.00 is "
                       "average. It doesn't count damage, utility or trades, so read it next to ADR and KAST. "
                       'The full working is on the <a href="index.html#rating">home page</a>.'),
        ("Server placing", "Where your Rating 1.0 finished among all 10 players in the server: 1st of 10 is the best. "
                           "An average finish of 5.5 is the middle."),
        ("Report card", f"Your game split into areas, each scored 1 to 10 by where you rank against everyone in the "
                        "server (Discipline against our own side only). "
                        f"{reportcard.STRONG:g} or above is Strong, {reportcard.WEAK:g} or below is Work on."),
        ("Overall score", "The plain average of your report card areas."),
        ("Sample size", f"Under {insights.SAMPLE_MIN} games, luck alone can move an average a lot, so those numbers "
                        "are marked as a guide only. Win rate needs 50 or more games before small gaps mean anything."),
        ("Man of the match", escape(MOTM_RULE.replace("Man of the match: the", "The"))),
        ("MOD, Part MOD, Solo and FACEIT", "MOD: all five of us. Part MOD: two to four of us. Solo: one of us in "
                                          "Premier on his own. FACEIT: one of us on FACEIT. Team numbers use MOD and Part "
                                          "MOD games only; Solo and FACEIT count on that player's own page."),
    ]
    player = [
        ("Attributes", "The shape at the top of a player page: six areas scored 1 to 10 by where he ranked in the "
                       "server, averaged over his games. The blue goal shape is a typical player from our games "
                       "(never us), either in the same role or at a Premier rating: pick which in Compare with."),
        ("Playing style", "His usual role on each side, from where he stood and what he did each round. On CT: "
                          f"Anchor ({roles.ROLE_INFO[('CT', 'Anchor')]}) or Rotator ({roles.ROLE_INFO[('CT', 'Rotator')]}). "
                          f"On T: Entry ({roles.ROLE_INFO[('T', 'Entry')]}), Support, or Lurker "
                          f"({roles.ROLE_INFO[('T', 'Lurker')]}). The AWPer is whoever held the AWP most. "
                          "A team role is the one the team gives him."),
        ("Premier \"Plays like\"", "A rough guide: the Premier rating that usually goes with how he performs against "
                                    "the lobbies we play, shown as the middle half of his games. It reads entry players "
                                    "high and anchors low."),
        ("Form guide", f"His Rating 1.0 in his last {insights.SAMPLE_MIN} games against the {insights.SAMPLE_MIN} "
                       f"before them. Up or down means a change of at least {insights.FORM_STEP:.2f}. It starts at "
                       f"{2 * insights.SAMPLE_MIN} games; until then his last 10 games show as a rough hint."),
        ("Who's in form (home page)", f"The same idea with the overall score: a change of at least {FORM_LEVEL} "
                                      "is Up or Down, otherwise Level."),
        ("Rank history", "His Premier rating after each game, main account only, with the team goal marked."),
        ("Top stats", "His best numbers against everyone in the server. \"Better than 78%\" means he beat 78% of "
                      "the other players on that number, on average."),
        ("Lobby strength", "The average Premier rating of everyone in his servers, and how he plays in the easier "
                           "and the tougher half of his games."),
        ("Trend line", "The dashed line on the overall score chart: the straight line that best fits all his scores."),
        ("Clip moments", "Rounds worth recording for a highlight video: multi-kills, clutches, quick kills and flashy "
                         "ones. Each gives a Replay command to jump straight there in the CS2 replay."),
        ("Our mission", "The team's Premier goal on the home page, from each player's latest rating on his main account."),
    ]
    areas = [(name, escape(info[0])) for name, info in reportcard.AREA_INFO.items()]
    maps = [
        ("Caller page", "How an AI pro caller would set us up on each map, from what happens in our demos. "
                        "\"Won 12 of 16\" means the player started in that spot 16 times and we won 12 of those rounds."),
        ("Playbook boards", "Where each of us starts on CT and on T. Use plus and minus to zoom, and drag to move."),
        ("Positions and where he dies", "On a player page: where he was 20 seconds into each round, and a dot for "
                                        "every death, gold on T and blue on CT."),
    ]
    site = [
        ("Written by AI", "Coach's notes, reviews, caller's views and practice focuses are written by AI from the "
                          "demos, and can get things wrong. The numbers are counted straight from the demos."),
        ("Opponents", "Shown as Opponent 1 to 5. Their names stay off the site."),
        ("Team menu", "Caller, Practice, Playbook and Write a post are in the Team menu. Caller, Practice and Playbook are for the team "
                      "only: enter the team code once on each device to open them. Ask the admin for the code."),
        ("Player blogs", "Each player can write an About section and posts on their own page. Tap Write a post, "
                         "enter the team code, write it and send it to the admin. It goes live once they approve it. "
                         "To change or remove a post, send the admin its Post ID, shown at the bottom of the post."),
        ("Themes", "Pick one from the Theme menu at the top: Dust2, a map, or Pro-HL. It changes the colours and "
                   "background, and your browser remembers it."),
        ("Music", "On by default, quietly, from your first tap or click. The Music button turns it off, and the "
                  "site remembers."),
        ("Dates", "Newer games show when the demo file was saved, usually the day of the game. Older games show "
                  "when the demo was added."),
    ]
    body = (pagehead.page_head("Help", "help", "<p>What every number and label on the site means. "
                                                "Tap a heading to open it.</p>")
            + "<section><h2>The basics</h2>" + dl(basics) + "</section>"
            + _fold("<section><h2>Ratings and scores</h2>" + dl(ratings) + "</section>")
            + _fold("<section><h2>On a player page</h2>" + dl(player) + "</section>")
            + _fold("<section><h2>Report card areas</h2><p class=\"small\">How to improve each one is on every "
                    "player's report card.</p>" + dl(areas) + "</section>")
            + _fold("<section><h2>Maps and the caller</h2>" + dl(maps) + "</section>")
            + _fold("<section><h2>About the site</h2>" + dl(site) + "</section>"))
    return _shell("Help", body, roster, "", "What every number and label on the MOD site means.")


def render_post(player: dict, post: "blog.Post", roster: list[dict]) -> str:
    """A player's post on its own page, so it can be shared as a link."""
    return _shell(f"{post.title} by {player['name']}", blog.post_body(player, post, "../../../"), roster, "../../../",
                  f"{post.title}: a post by {player['name']} of MOD.",
                  bg=PLAYER_BG.get(player.get("slug", "")))


def render_blog(roster: list[dict], blog_dir: Path = blog.BLOG_DIR) -> str:
    """The Blog page: every player's posts in one list, newest first."""
    return _shell("Blog", blog.index_body(roster, "", blog_dir), roster, "",
                  "Posts from the MOD players, newest first.")


def render_write(roster: list[dict]) -> str:
    """The page where a player writes a post or About section and sends it to Treb."""
    return _shell("Write a post", blog.write_body(roster, "") + f"<script>{teamlock.KEY_JS}</script>", roster, "",
                  "Write a post or About section for your MOD player page.")
