"""Build the public MOD team site into docs/ from the local stats, reviews and profiles.

Run:  python scripts/build_site.py
Rebuilds docs/ from scratch, then runs the privacy check. Exits 1 (and prints
the problems) if any SteamID, a real name (team.json "real_names") or an opponent name got through.
"""

import datetime
import hashlib
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sitebuild import newsbar  # noqa: E402
from sitebuild import blog, callertools, playboards, playbook, profilecheck, render, teamlock, winpredict  # noqa: E402
from sitebuild.data import load_matches, load_notes, load_roster, load_solo, roster_sid_names  # noqa: E402
from sitebuild.privacy import all_opponent_names, all_stand_in_names, leak_check  # noqa: E402

PKG = Path(__file__).resolve().parent / "sitebuild"



def _thumb(src, dest, size: int = 160) -> None:
    """A small copy of a map radar for icons and lists, so pages don't load the full 1024 picture."""
    from PIL import Image
    with Image.open(src) as im:
        im = im.convert("RGBA")
        im.thumbnail((size, size))
        im.save(dest, optimize=True)

def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _clear(out: Path) -> None:
    """Delete everything in out. Empty folders that Windows/OneDrive has locked are left
    in place (they're reused), so no stale file survives a rebuild."""
    for path in sorted(out.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if path.is_dir():
            try:
                path.rmdir()
            except OSError:
                pass
        else:
            path.unlink()


def build(root: Path, out: Path) -> list[str]:
    root, out = Path(root).resolve(), Path(out).resolve()
    if out == root or out in root.parents:
        raise ValueError(f"Refusing to wipe {out}: it contains the project")
    matches = load_matches(root / "reports")
    # Games a player played without the team: on his own page only, never in team numbers.
    solo = load_solo(root / "reports")
    solo_all = [m for games in solo.values() for m in games]
    roster = load_roster(root / "team.json")
    notes = load_notes(root / "reports")
    # Team only pages are scrambled with the team code. No code, no build: never publish them open.
    code = teamlock.team_code(root)
    out.mkdir(parents=True, exist_ok=True)
    _clear(out)

    team_md = (root / "profiles" / "team-mod.md").read_text(encoding="utf-8")
    render.NEWS = newsbar.items(matches, roster, blog.all_posts(roster), datetime.date.today())
    _write(out / "index.html", render.render_home(matches, roster, team_md, notes))
    changelog = Path(__file__).resolve().parent / "sitebuild" / "changelog.md"
    if changelog.exists():
        _write(out / "whatsnew.html",
               render.render_changelog(changelog.read_text(encoding="utf-8"), matches, roster))
    caller = playbook.PRIVATE / "caller.md"
    if not caller.exists():
        raise FileNotFoundError(f"The caller notes are missing: {caller}")
    _write(out / "caller.html",
           render.render_caller(caller.read_text(encoding="utf-8"), matches, roster,
                               callertools.write_replays(matches, roster, out / "assets" / "replays")))
    _write(out / "clubhouse.html", render.render_clubhouse(matches, roster))
    _write(out / "practice.html", render.render_practice(
        matches, roster, team_md, caller.read_text(encoding="utf-8") if caller.exists() else ""))
    boards = playboards.load()
    playboards.write(boards, out)
    _write(out / "playbook.html", render.render_playbook(roster, boards, matches))
    _write(out / "help.html", render.render_help(roster, matches))
    _write(out / "write.html", render.render_write(roster))
    _write(out / "blog.html", render.render_blog(roster, blog.BLOG_DIR))
    for p in roster:
        profile_md = (root / p["profile_path"]).read_text(encoding="utf-8")
        _write(out / "players" / f'{p["slug"]}.html',
               render.render_player(p, matches, profile_md, roster, solo=solo.get(p["slug"], []),
                                    blog_dir=blog.BLOG_DIR))
        # His posts, each on its own page so it can be shared.
        for post in blog.load_posts(p["slug"], blog.BLOG_DIR):
            _write(out / "players" / p["slug"] / "posts" / f"{post.folder}.html",
                   render.render_post(p, post, roster))
    sids = roster_sid_names(roster)
    preds = winpredict.predictions(matches)
    for i, m in enumerate(matches, 1):
        review = m.review_path.read_text(encoding="utf-8") if m.review_path else None
        _write(out / "matches" / f"{m.match_id}.html",
               render.render_match(m, roster, review, number=i,
                                   other_opponents=all_opponent_names(matches + solo_all),
                                   other_stand_ins=all_stand_in_names(matches + solo_all, sids),
                                   notes=notes, prediction=preds.get(m.match_id)))

    everyone = matches + solo_all
    for m in solo_all:
        review = m.review_path.read_text(encoding="utf-8") if m.review_path else None
        _write(out / "matches" / f"{m.match_id}.html",
               render.render_match(m, roster, review, number=None,
                                   other_opponents=all_opponent_names(everyone),
                                   other_stand_ins=all_stand_in_names(everyone, sids)))

    (out / "assets" / "maps").mkdir(parents=True, exist_ok=True)
    # Images the stylesheet uses get a version stamp from their contents, so browsers
    # fetch a new picture when it changes instead of showing a saved copy.
    css = (PKG / "style.css").read_text(encoding="utf-8")
    def _stamp(m):
        f = PKG / "assets" / m.group(2)
        if not f.exists():
            return m.group(0)
        return f'url({m.group(1)}{m.group(2)}?v={hashlib.md5(f.read_bytes()).hexdigest()[:8]}{m.group(1)})'
    css = re.sub(r'url\((["\']?)([\w./-]+\.(?:jpg|jpeg|png|webp|svg|woff2))\1\)', _stamp, css)
    (out / "assets" / "style.css").write_text(css, encoding="utf-8")
    for f in (PKG / "assets").rglob("*"):
        if f.is_file():
            dest = out / "assets" / f.relative_to(PKG / "assets")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dest)
    (out / "assets" / "maps" / "thumbs").mkdir(parents=True, exist_ok=True)
    for png in (PKG / "maps").glob("*.png"):
        shutil.copy2(png, out / "assets" / "maps" / png.name)
        _thumb(png, out / "assets" / "maps" / "thumbs" / png.name)
    # Photos from the players' About sections and posts.
    if blog.BLOG_DIR.is_dir():
        for f in blog.BLOG_DIR.rglob("*.webp"):
            dest = out / "assets" / "blog" / f.relative_to(blog.BLOG_DIR)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dest)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    (out / "CNAME").write_text(render.SITE_DOMAIN + "\n", encoding="utf-8")
    # The privacy check reads the pages while they're still readable, then the Team pages are scrambled.
    problems = leak_check(out, all_opponent_names(everyone) | all_stand_in_names(everyone, sids))
    teamlock.lock_site(out, code)
    return problems


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    out = root / "docs"
    problems = build(root, out)
    pages = len(list(out.rglob("*.html")))
    if problems:
        print(f"Built {pages} pages, but the privacy check FAILED:")
        for p in problems:
            print(f"  {p}")
        return 1
    print(f"Built {pages} pages, privacy check clean")
    # A warning, not a stop: profile text left behind after new demos were added.
    stale = profilecheck.stale_profiles(root, load_matches(root / "reports"),
                                        load_roster(root / "team.json"))
    if stale:
        print("WARNING: these profiles need rewriting for the new games:")
        for s in stale:
            print(f"  {s}")
    else:
        print("Profiles up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
