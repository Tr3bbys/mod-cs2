"""Background music button and Play of the month, both driven by media.json.

Nothing shows until media.json names a music file that exists in assets/, or a clip link."""
from __future__ import annotations

import hashlib
import json
import re
from html import escape
from pathlib import Path

PKG = Path(__file__).resolve().parent
MUSIC_VOLUME = 0.12  # quiet: background only


def load() -> dict:
    path = PKG / "media.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def embed_url(url: str) -> str | None:
    """A clip link turned into the address that plays it inside the page. None if the site isn't known."""
    url = url.strip()
    m = re.search(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/)|youtu\.be/)([\w-]{11})", url)
    if m:
        return f"https://www.youtube-nocookie.com/embed/{m.group(1)}?rel=0"
    m = re.search(r"streamable\.com/(?:e/)?(\w+)", url)
    if m:
        return f"https://streamable.com/e/{m.group(1)}"
    return None


def music_html(base: str) -> str:
    """Music on/off button plus the player. On unless the visitor turns it off; the choice is remembered."""
    music = load().get("music") or {}
    f = music.get("file")
    if not f or not (PKG / "assets" / f).exists():
        return ""
    def src(name):
        return f'{base}assets/{escape(name)}?v={hashlib.md5((PKG / "assets" / name).read_bytes()).hexdigest()[:8]}'
    # A theme can have its own track (Pro-HL and the map themes do); it swaps in when that theme is picked.
    alts = {t: src(v["file"]) for t, v in (music.get("themes") or {}).items()
            if v.get("file") and (PKG / "assets" / v["file"]).exists()}
    alt_attrs = "".join(f' data-t-{escape(t)}="{u}"' for t, u in alts.items())
    return (f'<button type="button" id="musicbtn" class="musicbtn" aria-pressed="true">Music: on</button>'
            f'<audio id="music" data-main="{src(f)}"{alt_attrs} loop preload="none"></audio>'
            """<script>
(function () {
  var a = document.getElementById('music'), b = document.getElementById('musicbtn');
  a.volume = %s;
  // On unless the visitor has turned it off. Browsers only allow sound after a tap or click,
  // so if the first try is blocked it starts on the first tap or key press anywhere.
  // Saving can be blocked by some privacy settings; the music still works, it just won't remember.
  var ls = {
    get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  };
  var want = ls.get('modMusic') !== 'off';
  function track() {
    var t = document.documentElement.getAttribute('data-theme') || '';
    return a.getAttribute('data-t-' + t) ? t : '';
  }
  function key() { return 'modMusicAt' + (a.dataset.track ? '_' + a.dataset.track : ''); }
  // Themes that share a file share one track, so moving between them carries on the same song.
  function load() {
    var t = track(), u = t ? a.getAttribute('data-t-' + t) : a.dataset.main;
    var id = t ? u.split('/').pop().split('?')[0].replace(/^music-|\.mp3$/g, '') : '';
    if (a.dataset.track === id && a.getAttribute('src')) return false;
    if (a.getAttribute('src')) ls.set(key(), a.currentTime);
    a.dataset.track = id; a.src = u;
    delete a.dataset.seeked; return true;
  }
  function show() { b.textContent = want ? 'Music: on' : 'Music: off'; b.setAttribute('aria-pressed', want); }
  function start() {
    if (!want || !a.paused) return;
    if (!a.dataset.seeked) { a.currentTime = parseFloat(ls.get(key()) || 0); a.dataset.seeked = 1; }
    a.play().catch(function () {});
  }
  b.addEventListener('click', function (e) {
    e.stopPropagation();
    want = !want; ls.set('modMusic', want ? 'on' : 'off');
    if (want) start(); else a.pause();
    show();
  });
  ['pointerdown', 'keydown'].forEach(function (t) { document.addEventListener(t, start); });
  document.addEventListener('modtheme', function () { if (load()) { a.pause(); start(); } });
  window.addEventListener('pagehide', function () { ls.set(key(), a.currentTime); });
  document.querySelectorAll('.potm video').forEach(function (v) {
    v.addEventListener('play', function () { a.pause(); });
  });
  load(); show(); start();
})();
</script>""" % MUSIC_VOLUME)


def credits() -> list[str]:
    """Footer credit lines for each music file that's actually on the site."""
    music = load().get("music") or {}
    out = []
    for item in [music, *(music.get("themes") or {}).values()]:
        if (item.get("file") and item.get("credit") and item["credit"] not in out
                and (PKG / "assets" / item["file"]).exists()):
            out.append(item["credit"])
    return out


def play_of_month_html(roster: list[dict], base: str = "") -> str:
    """Home page: the latest Play of the month, playing on the page, plus earlier ones as links."""
    plays = load().get("play_of_month") or []
    if not plays:
        return ""
    names = {p["slug"]: p["name"] for p in roster}

    def player(p):
        return escape(names.get(p.get("player", ""), ""))

    top = plays[0]
    url = top.get("url", "")
    src = embed_url(url)
    if top.get("file"):
        frame = (f'<video controls preload="metadata" playsinline src="{base}assets/clips/{escape(top["file"])}">'
                 "</video>")
    elif src:
        frame = (f'<iframe src="{escape(src)}" title="Play of the month" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" '
                 'allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>')
    else:
        frame = f'<p><a href="{escape(url)}" rel="noopener" target="_blank">Watch the clip</a></p>'
    earlier = "".join(
        f'<li>{escape(p.get("month", ""))}: <a href="{escape(p.get("url", ""))}" rel="noopener" target="_blank">'
        f'{escape(p.get("title", "Clip"))}</a> ({player(p)})</li>' for p in plays[1:] if p.get("url"))
    return (f'<section class="potm"><h2>Play of the month: {escape(top.get("month", ""))}</h2>'
            f'<p><b>{player(top)}</b>{": " + escape(top["title"]) if top.get("title") else ""}</p>'
            f'<div class="potmframe">{frame}</div>'
            + (f"<h3>Earlier plays of the month</h3><ul>{earlier}</ul>" if earlier else "")
            + "</section>")
