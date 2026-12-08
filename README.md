# CS2 Demo Mentor

A local Claude Code project that turns your CS2 demo files into coached match
reviews, then cleans up after itself.

## One-time setup

1. Install Python 3.9+ if you don't have it already.
2. Open a terminal in this folder (`CS2 Demos`) and run:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
   (On future sessions you only need `.venv\Scripts\activate` again, not the
   install step, unless requirements.txt changes.)
3. Make sure you have Claude Code installed and can run `claude` from this
   folder.

## Using it

1. Drop a `.dem` or `.dem.bz2` file straight into this folder (same place you
   already had them). A `.dem.bz2` — the compressed format CS2's own
   match-replay download gives you — is handled automatically; you don't need
   to unzip it yourself.
2. Open a terminal here (with the venv activated) and run `claude`.
3. Just talk to it normally — e.g. "I've dropped a new demo, take a look" —
   or ask a specific question straight away. `CLAUDE.md` tells it to check
   for demo files automatically and walk through the review process itself:
   parse the demo, write the review, update your running profile, then delete
   the raw demo file (the review and profile are what's kept). If there's a
   backlog of several demos, it'll ask how you want to work through them
   rather than just grinding through all of them unasked.
4. Reviews land in `reports\` as dated Markdown files. Your long-term picture
   lives in `player-profile.md` at the top level.

## Folder layout

```
CS2 Demos/                  <- project root; drop .dem / .dem.bz2 files directly here
  CLAUDE.md                 <- the mentor's instructions (persona + workflow)
  player-profile.md         <- your running strengths/weaknesses picture
  team.json                 <- MOD roster with SteamIDs (how players are identified)
  profiles/                 <- one profile per MOD teammate + team-mod.md for team patterns
  requirements.txt
  scripts/
    parse_demo.py           <- does the actual demo parsing and stat-crunching
  reports/                  <- one stats file + one review per demo, kept long-term
  *.dem / *.dem.bz2          <- your demo files; deleted automatically once reviewed
```

## Parser status

`scripts/parse_demo.py` was validated on 2026-12-08 against a real Valve
matchmaking demo (Cache) and rewritten where the original assumptions were
wrong. Each stats file still has a `warnings` section that flags disconnects,
players on your side who aren't in `team.json`, or anything that didn't parse.

## The starting batch

There were 13 `.dem.bz2` files already in this folder when it was set up —
that's a real backlog, not a quick single review. When you run `claude` for
the first time, expect it to flag that and ask how you want to work through
them (all at once, a few at a time, or one at a time) rather than assume.

## Why demos get deleted automatically

Demo files are large (the starting batch ran 100-225MB each compressed, likely
more once decompressed) and you'll be dropping in new ones regularly. The
point of this setup is that the *review* and your *running profile* are the
things worth keeping — the raw replay file isn't needed again once it's been
turned into a report, so it's deleted once that report exists, to keep this
folder from filling up your disk over time.

If you ever want to keep a specific demo (a standout game, something to review
with teammates later), move it out of this folder into somewhere else before
running Claude Code, or just say so and it won't delete that one.

## Team site

The stats, reviews and profiles are also published as a small website for the
team (GitHub Pages, served from the `docs/` folder).

- Build it: `python scripts/build_site.py`. This rebuilds `docs/` from
  `reports/`, `profiles/`, `player-profile.md` and `team.json`, then runs a
  privacy check. The build fails if a SteamID, a real name or an opponent's
  name would be published. Opponents show as Opponent 1 to 5.
- Map images: `python scripts/fetch_map_images.py` (needs `pip install awpy`).
  You only need to run it once, or when a new map turns up. The images are
  saved in `scripts/sitebuild/maps/`.
- Publish: `git add -A`, `git commit -m "Update site"`, `git push`.
- Only the built site and the scripts go to GitHub. Stats files, profiles,
  `team.json`, `CLAUDE.md`, tests and demos stay on this machine (see
  `.gitignore`).
