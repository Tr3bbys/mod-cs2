"""The LATEST news bar under the header on every page (Treb, 31 Dec 2026).

Like a TV sports news line: recent blog posts, the last three results, and everyone's Premier
rating when there are no recent posts. Built with the site, so it changes when we build and push.
Only public facts: no opponent names, nothing locked."""
from __future__ import annotations

import datetime
from html import escape

from . import insights
from .bushintro import _name

POST_DAYS = 14   # a post counts as news for this long
RESULTS = 3
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _day(played: str) -> str:
    return f"{int(played[6:8])} {_MONTHS[int(played[4:6]) - 1]}" if len(played) == 8 else ""


def _result(m) -> tuple[str, str]:
    s = m.summary["score"]
    mp = m.map.removeprefix("de_").replace("_", " ").title()
    day = _day(m.played)
    return (f"MOD {s['my_team']}-{s['opponents']} on {mp}" + (f", {day}" if day else ""), f"matches/{m.match_id}.html")


def _premier(matches, roster) -> list[tuple[str, None]]:
    out, rated = [], []
    for p in roster:
        r, m = insights.latest_premier(matches, [p["steamid"]])
        if r is None:
            continue
        rated.append(r)
        ch = insights.premier_change(m, [p["steamid"]])
        tail = f", {'up' if ch > 0 else 'down'} {abs(ch):,} last game" if ch else ""
        out.append((f"{_name(p)} {int(r):,} Premier{tail}", None))
    if rated:
        out.append((f"Team average {round(sum(rated) / len(rated)):,} Premier", None))
    return out


def items(matches, roster, posts, today: datetime.date) -> list[tuple[str, str | None]]:
    """(text, link from the site root or None), newest news first. No team games: nothing."""
    team = [m for m in matches if m.number is not None]
    if not team:
        return []
    recent = [(p, post) for p, post in posts if 0 <= (today - post.date).days <= POST_DAYS]
    news = [(f"New post: {post.title}, by {_name(p)}", f"players/{p['slug']}/posts/{post.folder}.html")
            for p, post in recent]
    news += [_result(m) for m in team[-RESULTS:][::-1]]
    if not recent:
        news += _premier(team, roster)
    return news


def html(news, base: str) -> str:
    if not news:
        return ""
    lis = "".join(f'<li><a href="{escape(base + link)}">{escape(t)}</a></li>' if link else f"<li>{escape(t)}</li>"
                  for t, link in news)
    return ('<div class="newsbar" aria-label="Latest news"><span class="nblabel">LATEST</span>'
            f'<div class="nbview"><div class="nbtrack"><ul>{lis}</ul><ul aria-hidden="true">{lis}</ul></div></div></div>')
