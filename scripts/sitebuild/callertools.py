"""Interactive tools on the Caller page, all built from the saved game copies (reports/gamedata).

- Round replay: every round of every game with saved positions, one frame a second, played on the radar.
- Plants and retakes: where the bomb went down on each map, and whether we won the round.
- Player records: tap a player on a setup board to see how each spot has gone for him.
- Build your setup: place the five of us and see each player's record at that spot.

Nothing is guessed: positions, plants and kills are read straight from the demos. Opponents and
stand-ins are never named, and no SteamIDs leave this module: players are a roster slug, "stand"
(a stand-in on our side) or "opp"."""
from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path

from . import insights, playbook
from .data import Match
from .deathmaps import CT_COLOUR, T_COLOUR, _calibration

TICKS_PER_FRAME = 64          # one frame a second at 64 tick
AFTER_END_S = 3               # keep a few seconds after the round ends
FLASH_S = 1.5                 # a flash is over almost at once; shown briefly where it went off
SMOKE_S, FIRE_S = 18, 7       # the usual time a smoke and a molotov fire last; the demo copies don't record when each one ends


ZOOM = ('<div class="pzoom"><button type="button" data-z="in" aria-label="Zoom in">+</button>'
        '<button type="button" data-z="out" aria-label="Zoom out">&minus;</button>'
        '<button type="button" data-z="reset">Reset</button></div>')


def _svg_open(mp: str, label: str) -> str:
    box = " ".join(map(str, playbook._crop(mp)))
    return (f'{ZOOM}<svg viewBox="{box}" data-home="{box}" role="img" aria-label="{escape(label)}">'
            f'<image href="assets/maps/{mp}.png" width="1024" height="1024"/>')


def _gamedata(m: Match) -> Path | None:
    p = m.stats_path.parent / "gamedata" / m.stats_path.name.replace("_stats.json", "")
    return p if (p / "ticks.parquet").exists() and (p / "meta.json").exists() else None


def _px(cal: dict, x: float, y: float) -> tuple[int, int]:
    return round((x - cal["pos_x"]) / cal["scale"]), round((cal["pos_y"] - y) / cal["scale"])


def _ids(roster: list[dict]) -> dict[str, str]:
    return {str(s): p["slug"] for p in roster for s in p.get("steamids", [p["steamid"]])}


def _round_of(rounds: list[dict], tick: int) -> dict | None:
    for r in rounds:
        if r["start"] <= tick <= r["end"] + AFTER_END_S * TICKS_PER_FRAME:
            return r
    return None


def replay(m: Match, roster: list[dict]) -> dict | None:
    """One game as replay data, or None if it has no saved positions."""
    gd, cal = _gamedata(m), _calibration().get(m.map)
    if not gd or not cal:
        return None
    import pandas as pd
    meta = json.loads((gd / "meta.json").read_text(encoding="utf-8"))
    ours = {r["round"]: r for r in m.summary["rounds"]}
    ids = _ids(roster)
    low = cal.get("lower_below_z")
    ticks = pd.read_parquet(gd / "ticks.parquet", columns=["tick", "steamid", "team_num", "X", "Y", "Z", "is_alive"])
    ticks["steamid"] = ticks["steamid"].astype(str)
    deaths = (pd.read_parquet(gd / "event_player_death.parquet",
                              columns=["tick", "user_steamid", "user_team_num", "user_X", "user_Y"])
              if (gd / "event_player_death.parquet").exists() else None)
    plants = (pd.read_parquet(gd / "event_bomb_planted.parquet", columns=["tick", "user_X", "user_Y"])
              if (gd / "event_bomb_planted.parquet").exists() else None)
    def _events(name):
        f = gd / f"event_{name}.parquet"
        return pd.read_parquet(f, columns=["tick", "x", "y"]) if f.exists() else None
    smokes, fires = _events("smokegrenade_detonate"), _events("inferno_startburn")
    # Flashes carry the longest blind they caused, from the blind events at the same tick and grenade.
    flashes, blind = None, {}
    if (gd / "event_flashbang_detonate.parquet").exists():
        flashes = pd.read_parquet(gd / "event_flashbang_detonate.parquet", columns=["tick", "entityid", "x", "y"])
        if (gd / "event_player_blind.parquet").exists():
            b = pd.read_parquet(gd / "event_player_blind.parquet", columns=["tick", "entityid", "blind_duration"])
            blind = b.groupby(["tick", "entityid"]).blind_duration.max().to_dict()

    def _flash_spots(a, b):
        if flashes is None:
            return []
        seg = flashes[(flashes.tick >= a) & (flashes.tick <= b)]
        return [[round((int(t) - a) / TICKS_PER_FRAME, 1), *_px(cal, x, y), round(float(blind.get((t, e), 0) or 0), 1)]
                for t, e, x, y in seg.itertuples(index=False) if x == x and y == y]

    def _spots(df, a, b):
        if df is None:
            return []
        seg = df[(df.tick >= a) & (df.tick <= b)]
        return [[round((int(t) - a) / TICKS_PER_FRAME, 1), *_px(cal, x, y)]
                for t, x, y in seg.itertuples(index=False) if x == x and y == y]

    out = []
    for r in meta["rounds"]:
        mine = ours.get(r["n"])
        if not mine:
            continue
        our_team = 3 if mine["side"] == "CT" else 2
        stop = r["end"] + AFTER_END_S * TICKS_PER_FRAME
        frames = (stop - r["start"]) // TICKS_PER_FRAME + 1
        seg = ticks[(ticks.tick >= r["start"]) & (ticks.tick <= stop)]
        players = []
        for sid, rows in seg.groupby("steamid"):
            teams = rows.team_num.dropna()
            team = int(teams.mode().iloc[0]) if len(teams) else 0
            if team not in (2, 3):
                continue
            who = ids.get(sid) or ("stand" if team == our_team else "opp")
            pos = [-1] * (frames * 2)
            lower = ["0"] * frames
            for t, x, y, z, alive in rows[["tick", "X", "Y", "Z", "is_alive"]].itertuples(index=False):
                f = (int(t) - r["start"]) // TICKS_PER_FRAME
                if not alive or f >= frames or pos[f * 2] != -1 or x != x or y != y:
                    continue
                pos[f * 2], pos[f * 2 + 1] = _px(cal, x, y)
                if low is not None and z < low:
                    lower[f] = "1"
            p = {"k": who, "s": "CT" if team == 3 else "T", "p": pos}
            if low is not None and "1" in lower:
                p["lo"] = "".join(lower)
            players.append(p)
        kills = []
        if deaths is not None:
            for t, sid, team, x, y in deaths[(deaths.tick >= r["start"]) & (deaths.tick <= stop)].itertuples(index=False):
                if x != x or y != y or team != team:
                    continue
                kills.append([round((int(t) - r["start"]) / TICKS_PER_FRAME, 1), *_px(cal, x, y),
                              1 if int(team) == our_team else 0])
        plant = None
        if plants is not None:
            got = plants[(plants.tick >= r["start"]) & (plants.tick <= r["end"])]
            if len(got):
                t, x, y = got.iloc[0]
                plant = [round((int(t) - r["start"]) / TICKS_PER_FRAME, 1), *_px(cal, x, y)]
        out.append({"n": r["n"], "side": mine["side"], "won": bool(mine["won"]),
                    "end": (r["end"] - r["start"]) // TICKS_PER_FRAME, "frames": frames,
                    "players": players, "kills": kills, "plant": plant,
                    "smokes": _spots(smokes, r["start"], stop), "fires": _spots(fires, r["start"], stop),
                    "flashes": _flash_spots(r["start"], stop)})
    return {"map": m.map, "scale": cal["scale"], "rounds": out} if out else None


def write_replays(matches: list[Match], roster: list[dict], folder: Path) -> set[str]:
    """Write one script file per game, loaded only when someone picks that game. Returns the match ids written."""
    folder.mkdir(parents=True, exist_ok=True)
    done = set()
    for m in matches:
        data = replay(m, roster)
        if not data:
            continue
        (folder / f"{m.match_id}.js").write_text(
            "window.MODREPLAY=window.MODREPLAY||{};window.MODREPLAY[" + json.dumps(m.match_id) + "]="
            + json.dumps(data, separators=(",", ":")) + ";", encoding="utf-8")
        done.add(m.match_id)
    return done


def plant_points(matches: list[Match], mp: str) -> list[dict]:
    """Every plant on this map in games with saved copies: our side, site, won, radar spot."""
    cal = _calibration().get(mp)
    if not cal:
        return []
    import pandas as pd
    pts = []
    for m in matches:
        gd = _gamedata(m) if m.map == mp else None
        if not gd or not (gd / "event_bomb_planted.parquet").exists():
            continue
        meta = json.loads((gd / "meta.json").read_text(encoding="utf-8"))
        ours = {r["round"]: r for r in m.summary["rounds"]}
        df = pd.read_parquet(gd / "event_bomb_planted.parquet", columns=["tick", "user_X", "user_Y", "user_last_place_name"])
        for t, x, y, place in df.itertuples(index=False):
            r = _round_of(meta["rounds"], int(t))
            mine = ours.get(r["n"]) if r else None
            if not mine:
                continue
            site = {"BombsiteA": "A", "BombsiteB": "B"}.get(place or "", "")
            pts.append({"side": mine["side"], "won": bool(mine["won"]), "site": site, "xy": _px(cal, x, y)})
    return pts


def _plant_svg(mp: str, pts: list[dict], side: str) -> str:
    marks = []
    for p in pts:
        x, y = p["xy"]
        if p["won"]:
            marks.append(f'<circle cx="{x}" cy="{y}" r="15" fill="#3FCF8E" stroke="#0B0704" stroke-width="4"/>')
        else:
            marks.append(f'<circle cx="{x}" cy="{y}" r="13" fill="none" stroke="#FF6B5B" stroke-width="7"/>')
    lines = []
    for site in ("A", "B"):
        s = [p for p in pts if p["site"] == site]
        if s:
            won = sum(p["won"] for p in s)
            lines.append(f"<li><b>{site} site:</b> {len(s)} plants, we won {won} of those rounds</li>")
    title = "We planted (T side)" if side == "T" else "They planted, we retook or lost (CT side)"
    return (f'<figure class="pboard plantmap">{_svg_open(mp, title)}{"".join(marks)}</svg>'
            f'<figcaption><span class="dot {side.lower()}"></span> {escape(title)}<ul>{"".join(lines)}</ul></figcaption></figure>')


def plants_html(matches: list[Match], mp: str) -> str:
    pts = plant_points(matches, mp)
    if not pts:
        return ""
    figs = "".join(_plant_svg(mp, [p for p in pts if p["side"] == s], s) for s in ("T", "CT")
                   if any(p["side"] == s for p in pts))
    return ('<h3>Plants and retakes</h3><p class="small">Every plant in our games here. '
            '<span class="key won"></span> a filled dot means we won the round, '
            '<span class="key lost"></span> a ring means we lost it.</p>'
            f'<div class="pboards">{figs}</div>')


def spot_data(matches: list[Match], mp: str, roster: list[dict]) -> dict:
    """Each player's record at each spot on this map, for the tap and build tools."""
    out = {}
    for side in ("CT", "T"):
        sp = insights.spots(matches, mp, side, roster)
        out[side] = {pl["slug"]: [{"place": s["place"], "label": playbook.place_label(s["place"]),
                                   "rounds": s["rounds"], "won": s["won"], "early": s["early"], "kills": s["kills"]}
                                  for s in pl["spots"]] for pl in sp["players"] if pl.get("slug")}
    return out


def build_html(mp: str, roster: list[dict]) -> str:
    """Build your setup: every named place we have stood in on this map, as a tap target."""
    cal = _calibration().get(mp)
    places = playbook._load("maps/places.json").get(mp, {})
    if not cal or not places:
        return ""
    low = cal.get("lower_below_z")
    dots = []
    for name, (x, y, z, _n) in places.items():
        px, py = _px(cal, x, y)
        label = playbook.place_label(name) + (" (lower level)" if low is not None and z < low else "")
        dots.append(f'<g class="bplace" data-place="{escape(name)}" data-x="{px}" data-y="{py}" tabindex="0">'
                    f'<circle cx="{px}" cy="{py}" r="18"/><title>{escape(label)}</title></g>')
    chips = "".join(f'<button type="button" class="bchip" data-slug="{p["slug"]}">'
                    f'<img src="assets/shirts/{p["slug"]}-small.webp" alt="">{escape(p["name"])}</button>' for p in roster)
    return (f'<h3>Build your setup</h3><p class="small">Pick a side, tap a player, then tap a spot on the map. '
            f'Each player\'s record from that spot shows underneath.</p>'
            f'<div class="builder" data-map="{mp}"><div class="bside"><button type="button" class="on" data-side="CT">CT</button>'
            f'<button type="button" data-side="T">T</button><button type="button" class="breset">Clear</button></div>'
            f'<div class="bchips">{chips}</div>'
            f'<figure class="pboard">{_svg_open(mp, "Build your setup")}{"".join(dots)}<g class="bmarks"></g></svg></figure>'
            f'<ul class="bresult"></ul></div>')


KEY = ('<ul class="rkey">'
       '<li><svg viewBox="0 0 40 40"><circle cx="20" cy="20" r="15" fill="#AEB4BD" stroke="#4C9BFF" stroke-width="4"/></svg>One of us on CT</li>'
       '<li><svg viewBox="0 0 40 40"><circle cx="20" cy="20" r="15" fill="#AEB4BD" stroke="#E0A23A" stroke-width="4"/></svg>One of us on T</li>'
       '<li><svg viewBox="0 0 40 40"><circle cx="20" cy="20" r="9" fill="#4C9BFF" fill-opacity=".55" stroke="#4C9BFF" stroke-width="4"/></svg>Opponent (blue CT, orange T)</li>'
       '<li><svg viewBox="0 0 40 40"><circle cx="20" cy="20" r="9" fill="#0B0704" stroke="#F3E7CF" stroke-width="4"/></svg>Stand-in on our side</li>'
       '<li><svg viewBox="0 0 40 40"><path d="M11 11l18 18m0-18l-18 18" stroke="#F3E7CF" stroke-width="5" stroke-linecap="round"/></svg>We killed an opponent</li>'
       '<li><svg viewBox="0 0 40 40"><path d="M11 11l18 18m0-18l-18 18" stroke="#FF6B5B" stroke-width="5" stroke-linecap="round"/></svg>One of us died</li>'
       '<li><svg viewBox="0 0 40 40"><circle cx="20" cy="20" r="16" fill="#C9C2B6" fill-opacity=".6" stroke="#E8E2D8" stroke-width="2"/></svg>Smoke: the ring counts down until it clears</li>'
       '<li><svg viewBox="0 0 40 40"><circle cx="20" cy="20" r="18" fill="#D7261E" fill-opacity=".3"/><path transform="translate(20 21)" d="M0 -14C3 -8 9 -5 9 2A9 9 0 0 1 -9 2C-9 -3 -5 -5 -4 -10C-2 -7 -1 -5 -1 -2C1 -4 1 -8 0 -14Z" fill="#FF4A1C" stroke="#FFD34A" stroke-width="2"/></svg>Fire (molotov): the ring counts down until it burns out</li>'
       '<li><svg viewBox="0 0 40 40"><path transform="translate(20 20)" d="M0 -15L3 -4L14 -6L5 1L11 11L0 5L-11 11L-5 1L-14 -6L-3 -4Z" fill="#FFFFFF" stroke="#BFD9FF" stroke-width="2"/></svg>Flash: the ring counts down the longest time it blinded someone</li>'
       '<li><svg viewBox="0 0 40 40"><rect x="7" y="11" width="26" height="18" rx="3" fill="#B3261E" stroke="#0B0704" stroke-width="2"/>'
       '<text x="20" y="24" text-anchor="middle" font-size="11" font-weight="700" fill="#FFF">C4</text></svg>Bomb planted</li>'
       '{lower}</ul><p class="small">Smokes and fires count down from the usual time they last (about 18 and 7 seconds), as the demo doesn\'t record when each one ends. Flash times are the real blind times from the demo.</p>')


LOWER_KEY = ('<li><svg viewBox="0 0 40 40"><circle cx="20" cy="20" r="14" fill="none" stroke="#F3E7CF" '
             'stroke-width="4" stroke-dasharray="6 5"/></svg>Dashed ring: on the lower level</li>')

def replay_html(matches: list[Match], mp: str, have: set[str]) -> str:
    games = [m for m in matches if m.map == mp and m.match_id in have]
    if not games:
        return ""
    opts = "".join(f'<option value="{m.match_id}">Match {m.number}, {m.summary["score"]["my_team"]}-{m.summary["score"]["opponents"]} '
                   f'{ {"win": "won", "draw": "drawn"}.get(m.summary["score"]["result"], "lost") }</option>'
                   for m in sorted(games, key=lambda g: -(g.number or 0)) if m.number)
    if not opts:
        return ""
    return (f'<h3>Round replay</h3><p class="small">Pick a game and a round, then press play. '
            f'Our players show with their badge and name, opponents as plain dots.</p>'
            f'<div class="replay" data-map="{mp}"><div class="rcontrols"><select class="rgame">{opts}</select>'
            f'<select class="rround"></select><button type="button" class="rplay">Play</button>'
            f'<input type="range" class="rslider" min="0" max="0" value="0" step="0.25" aria-label="Round time">'
            f'<span class="rtime">0:00</span></div>'
            f'<figure class="pboard">{_svg_open(mp, "Round replay")}<g class="rlayer"></g></svg>'
            f'<figcaption class="rinfo"></figcaption></figure>'
            + KEY.replace("{lower}", LOWER_KEY if (_calibration().get(mp) or {}).get("lower_below_z") is not None else "")
            + '</div>')


def panel_html(matches: list[Match], mp: str, roster: list[dict], have: set[str]) -> str:
    data = json.dumps(spot_data(matches, mp, roster), separators=(",", ":"))
    return (f'<script type="application/json" class="spotdata" data-map="{mp}">{data}</script>'
            + _fold(build_html(mp, roster)) + _fold(plants_html(matches, mp)) + _fold(replay_html(matches, mp, have)))


def _fold(html: str) -> str:
    """A tool that starts closed, its heading as the button, so the page isn't one long scroll."""
    return re.sub(r"^<h3>(.*?)</h3>", r'<details class="toolfold"><summary><h3>\1</h3></summary>', html, count=1) \
        + "</details>" if html.startswith("<h3>") else html


def page_script(roster: list[dict]) -> str:
    names = json.dumps({p["slug"]: p["name"] for p in roster})
    return ("<script>var MODNAMES=" + names + ",CTC='" + CT_COLOUR + "',TC='" + T_COLOUR + "'"
            + f",SMOKE_S={SMOKE_S},FIRE_S={FIRE_S},FLASH_S={FLASH_S},SMOKE_R=28,FIRE_R=22;</script>"
            + SCRIPT)


SCRIPT = r"""<script>
(function () {
  var NS = 'http://www.w3.org/2000/svg';
  function el(tag, at) { var e = document.createElementNS(NS, tag); for (var k in at) e.setAttribute(k, at[k]); return e; }
  function spots(panel) { var s = panel.querySelector('.spotdata'); return s ? JSON.parse(s.textContent) : {CT: {}, T: {}}; }
  function rec(s) {
    var t = 'won ' + s.won + ' of ' + s.rounds;
    if (s.kills) t += ', ' + s.kills + (s.kills === 1 ? ' kill' : ' kills');
    if (s.early) t += ', died early ' + (s.early === 1 ? 'once' : s.early === 2 ? 'twice' : s.early + ' times');
    return t;
  }

  // Tap a player on a setup board: his record at every spot on this map and side.
  document.querySelectorAll('.tabpanel').forEach(function (panel) {
    var data = spots(panel);
    panel.querySelectorAll('.pboards .pboard[data-side]').forEach(function (fig) {
      var side = fig.dataset.side, box = document.createElement('div');
      box.className = 'pinfo'; box.textContent = 'Tap a player on the map to see how each spot has gone for him.';
      fig.appendChild(box);
      fig.querySelectorAll('g[data-slug]').forEach(function (g) {
        g.style.cursor = 'pointer';
        g.addEventListener('click', function () {
          fig.querySelectorAll('g[data-slug]').forEach(function (o) { o.classList.toggle('picked', o === g); });
          var list = data[side][g.dataset.slug] || [], name = MODNAMES[g.dataset.slug];
          if (!list.length) { box.textContent = name + ': no rounds recorded on this side yet.'; return; }
          box.innerHTML = '<b></b><ul></ul>';
          box.querySelector('b').textContent = name + ' on ' + side + ' side, where he stood 20 seconds in:';
          list.slice(0, 6).forEach(function (s) {
            var li = document.createElement('li'); li.textContent = s.label + ': ' + rec(s); box.querySelector('ul').appendChild(li);
          });
        });
      });
    });

    // Build your setup.
    var b = panel.querySelector('.builder');
    if (b) {
      var side = 'CT', pick = null, setup = {CT: {}, T: {}}, marks = b.querySelector('.bmarks');
      function bdraw() {
        marks.innerHTML = '';
        var res = b.querySelector('.bresult'); res.innerHTML = '';
        var byPlace = {};
        Object.keys(setup[side]).forEach(function (slug) { (byPlace[setup[side][slug]] = byPlace[setup[side][slug]] || []).push(slug); });
        Object.keys(byPlace).forEach(function (place) {
          var g = b.querySelector('.bplace[data-place="' + place + '"]'), x = +g.dataset.x, y = +g.dataset.y;
          byPlace[place].forEach(function (slug, i) {
            var cx = x + (i - (byPlace[place].length - 1) / 2) * 48;
            marks.appendChild(el('circle', {cx: cx, cy: y, r: 21, fill: '#AEB4BD', stroke: side === 'CT' ? CTC : TC, 'stroke-width': 4}));
            marks.appendChild(el('image', {href: 'assets/shirts/' + slug + '-small.webp', x: cx - 17, y: y - 17, width: 34, height: 34}));
            var nm = el('text', {'class': 'bname', x: cx, y: i % 2 ? y + 41 : y - 29, 'text-anchor': 'middle'});  // two on one spot: second name goes below so they don't overlap
            nm.textContent = MODNAMES[slug]; marks.appendChild(nm);
          });
        });
        Object.keys(MODNAMES).forEach(function (slug) {
          var place = setup[side][slug], li = document.createElement('li');
          if (!place) return;  // only players placed on the map are listed
          {
            var s = (data[side][slug] || []).filter(function (x) { return x.place === place; })[0];
            var label = b.querySelector('.bplace[data-place="' + place + '"] title').textContent;
            li.textContent = MODNAMES[slug] + ', ' + label + ': ' + (s ? rec(s) : 'has not played here on this side in our games');
          }
          res.appendChild(li);
        });
        b.querySelectorAll('.bchip').forEach(function (c) {
          c.classList.toggle('on', c.dataset.slug === pick); c.classList.toggle('placed', !!setup[side][c.dataset.slug]);
        });
      }
      b.querySelectorAll('.bside button[data-side]').forEach(function (btn) {
        btn.addEventListener('click', function () {
          side = btn.dataset.side;
          b.querySelectorAll('.bside button[data-side]').forEach(function (o) { o.classList.toggle('on', o === btn); });
          bdraw();
        });
      });
      b.querySelector('.breset').addEventListener('click', function () { setup[side] = {}; pick = null; bdraw(); });
      b.querySelectorAll('.bchip').forEach(function (c) { c.addEventListener('click', function () { pick = c.dataset.slug; bdraw(); }); });
      b.querySelectorAll('.bplace').forEach(function (g) {
        function place() {
          if (!pick) { var free = Object.keys(MODNAMES).filter(function (s) { return !setup[side][s]; })[0]; pick = free || null; }
          if (!pick) return;
          setup[side][pick] = g.dataset.place;
          pick = Object.keys(MODNAMES).filter(function (s) { return !setup[side][s]; })[0] || null;
          bdraw();
        }
        g.addEventListener('click', place);
        g.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); place(); } });
      });
      pick = Object.keys(MODNAMES)[0];
      bdraw();
    }

    // Round replay.
    var rp = panel.querySelector('.replay');
    if (!rp) return;
    var game = rp.querySelector('.rgame'), roundSel = rp.querySelector('.rround'), slider = rp.querySelector('.rslider');
    var playBtn = rp.querySelector('.rplay'), layer = rp.querySelector('.rlayer'), info = rp.querySelector('.rinfo');
    var timeEl = rp.querySelector('.rtime'), cur = null, timer = null;
    function load(id, then) {
      if (window.MODREPLAY && MODREPLAY[id]) return then(MODREPLAY[id]);
      // Replays are scrambled with the team code; the unlocked Caller page knows how to open them.
      fetch('assets/replays/' + id + '.txt').then(function (r) { return r.text(); }).then(function (t) {
        var p = t.split('.'); return window.modUnscramble(p[0], p[1]);
      }).then(function (s) {
        window.MODREPLAY = window.MODREPLAY || {}; MODREPLAY[id] = JSON.parse(s); then(MODREPLAY[id]);
      });
    }
    function pickGame() {
      stop();
      load(game.value, function (g) {
        roundSel.innerHTML = '';
        g.rounds.forEach(function (r, i) {
          var o = document.createElement('option'); o.value = i;
          o.textContent = 'Round ' + r.n + ' (' + r.side + ', ' + (r.won ? 'won' : 'lost') + ')'; roundSel.appendChild(o);
        });
        cur = g; SMOKE_R = 144 / (g.scale || 5); FIRE_R = 110 / (g.scale || 5); pickRound();
      });
    }
    function pickRound() {
      stop(); var r = cur.rounds[+roundSel.value];
      slider.max = r.frames - 1; slider.value = 0;
      info.textContent = 'Round ' + r.n + ': we were ' + r.side + ' and ' + (r.won ? 'won' : 'lost') + ' it.';
      rdraw();
    }
    function at(p, f) {
      var i = Math.floor(f), j = Math.min(i + 1, p.length / 2 - 1), k = f - i;
      var ax = p[i * 2], ay = p[i * 2 + 1], bx = p[j * 2], by = p[j * 2 + 1];
      if (ax < 0) return null;
      if (bx < 0) return [ax, ay];
      return [ax + (bx - ax) * k, ay + (by - ay) * k];
    }
    function rdraw() {
      var r = cur.rounds[+roundSel.value], f = +slider.value;
      layer.innerHTML = '';
      r.kills.forEach(function (k) {
        if (k[0] > f) return;
        var c = k[3] ? '#FF6B5B' : '#F3E7CF';
        layer.appendChild(el('path', {d: 'M' + (k[1] - 9) + ' ' + (k[2] - 9) + 'l18 18m0 -18l-18 18', stroke: c, 'stroke-width': 5, 'stroke-linecap': 'round'}));
      });
      // A ring that empties as the time runs out.
      function ring(x, y, rad, left, colour) {
        layer.appendChild(el('circle', {cx: x, cy: y, r: rad, fill: 'none', stroke: '#0B0704', 'stroke-width': 7, 'stroke-opacity': 0.6}));
        layer.appendChild(el('circle', {cx: x, cy: y, r: rad, fill: 'none', stroke: colour, 'stroke-width': 5, pathLength: 100,
          'stroke-dasharray': (Math.max(0, left) * 100).toFixed(1) + ' 100', transform: 'rotate(-90 ' + x + ' ' + y + ')'}));
      }
      (r.smokes || []).forEach(function (g) {
        if (!(g[0] <= f && f < g[0] + SMOKE_S)) return;
        layer.appendChild(el('circle', {cx: g[1], cy: g[2], r: SMOKE_R, fill: '#C9C2B6', 'fill-opacity': 0.6}));
        ring(g[1], g[2], SMOKE_R, 1 - (f - g[0]) / SMOKE_S, '#F3EFE6');
      });
      (r.fires || []).forEach(function (g) {
        if (!(g[0] <= f && f < g[0] + FIRE_S)) return;
        layer.appendChild(el('circle', {cx: g[1], cy: g[2], r: FIRE_R, fill: '#D7261E', 'fill-opacity': 0.3}));
        ring(g[1], g[2], FIRE_R, 1 - (f - g[0]) / FIRE_S, '#FF4A1C');
        layer.appendChild(el('path', {d: 'M0 -14C3 -8 9 -5 9 2A9 9 0 0 1 -9 2C-9 -3 -5 -5 -4 -10C-2 -7 -1 -5 -1 -2C1 -4 1 -8 0 -14Z', transform: 'translate(' + g[1] + ' ' + g[2] + ') scale(1.3)', fill: '#FF4A1C', stroke: '#FFD34A', 'stroke-width': 2}));
      });
      (r.flashes || []).forEach(function (g) {
        var age = f - g[0], blind = g[3] || 0;
        if (age < 0 || age >= Math.max(FLASH_S, blind)) return;
        if (blind > 0) ring(g[1], g[2], 20, 1 - age / blind, '#BFD9FF');
        if (age >= FLASH_S) return;
        layer.appendChild(el('path', {d: 'M0 -15L3 -4L14 -6L5 1L11 11L0 5L-11 11L-5 1L-14 -6L-3 -4Z', transform: 'translate(' + g[1] + ' ' + g[2] + ') scale(' + (1.6 - age * 0.4).toFixed(2) + ')',
          fill: '#FFFFFF', 'fill-opacity': (1 - age / FLASH_S * 0.6).toFixed(2), stroke: '#BFD9FF', 'stroke-width': 2}));
      });
      if (r.plant && r.plant[0] <= f) {
        var x = r.plant[1], y = r.plant[2];
        layer.appendChild(el('rect', {x: x - 17, y: y - 12, width: 34, height: 24, rx: 4, fill: '#B3261E', stroke: '#0B0704', 'stroke-width': 3}));
        var c4 = el('text', {x: x, y: y + 6, 'text-anchor': 'middle', 'font-size': 16, 'font-weight': 700, fill: '#FFF'}); c4.textContent = 'C4';
        layer.appendChild(c4);
      }
      var names = [];
      r.players.forEach(function (p) {
        var xy = at(p.p, f); if (!xy) return;
        var col = p.s === 'CT' ? CTC : TC, lower = p.lo && p.lo[Math.round(f)] === '1';
        var ring = {cx: xy[0], cy: xy[1], stroke: col, 'stroke-width': 5};
        if (lower) ring['stroke-dasharray'] = '8 6';
        if (p.k === 'opp' || p.k === 'stand') {
          ring.r = 10; ring.fill = p.k === 'opp' ? col : '#0B0704'; ring['fill-opacity'] = p.k === 'opp' ? 0.55 : 1;
          layer.appendChild(el('circle', ring));
        } else {
          ring.r = 16; ring['stroke-width'] = 4; ring.fill = '#AEB4BD'; layer.appendChild(el('circle', ring));
          var im = el('image', {href: 'assets/shirts/' + p.k + '-small.webp', x: xy[0] - 13, y: xy[1] - 13, width: 26, height: 26});
          var t = el('title', {}); t.textContent = MODNAMES[p.k]; im.appendChild(t); layer.appendChild(im);
          var nm = el('text', {x: xy[0], y: xy[1] - 22, 'text-anchor': 'middle', 'class': 'rname'}); nm.textContent = MODNAMES[p.k].replace('\u272a', '').trim(); names.push(nm);
        }
      });
      names.forEach(function (n) { layer.appendChild(n); });
      var s = Math.floor(f); timeEl.textContent = Math.floor(s / 60) + ':' + ('0' + s % 60).slice(-2);
    }
    function stop() { if (timer) { clearInterval(timer); timer = null; } playBtn.textContent = 'Play'; }
    playBtn.addEventListener('click', function () {
      if (timer) return stop();
      if (+slider.value >= +slider.max) slider.value = 0;
      playBtn.textContent = 'Pause';
      timer = setInterval(function () {
        slider.value = Math.min(+slider.max, +slider.value + 0.25); rdraw();
        if (+slider.value >= +slider.max) stop();
      }, 125);
    });
    slider.addEventListener('input', rdraw);
    game.addEventListener('change', pickGame);
    roundSel.addEventListener('change', pickRound);
    var started = false;
    function start() { if (!started && rp.offsetParent) { started = true; pickGame(); } }
    document.querySelectorAll('.tabradio').forEach(function (r) { r.addEventListener('change', start); });
    start();
  });
})();
</script>"""
