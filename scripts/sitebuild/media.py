"""Background music button and Play of the month, both driven by media.json.

Nothing shows until media.json names a music file that exists in assets/, or a clip link."""
from __future__ import annotations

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
    """Music on/off button plus the player. Off until a visitor turns it on; the choice is remembered."""
    music = load().get("music") or {}
    f = music.get("file")
    if not f or not (PKG / "assets" / f).exists():
        return ""
    return (f'<button type="button" id="musicbtn" class="musicbtn" aria-pressed="false">Music: off</button>'
            f'<audio id="music" src="{base}assets/{escape(f)}" loop preload="none"></audio>'
            """<script>
(function () {
  var a = document.getElementById('music'), b = document.getElementById('musicbtn');
  a.volume = %s;
  function show(on) { b.textContent = on ? 'Music: on' : 'Music: off'; b.setAttribute('aria-pressed', on); }
  function start() { a.currentTime = parseFloat(localStorage.getItem('modMusicAt') || 0);
    a.play().then(function () { show(true); }).catch(function () { show(false); }); }
  b.addEventListener('click', function () {
    if (a.paused) { localStorage.setItem('modMusic', 'on'); start(); }
    else { a.pause(); localStorage.setItem('modMusic', 'off'); show(false); }
  });
  window.addEventListener('pagehide', function () { localStorage.setItem('modMusicAt', a.currentTime); });
  if (localStorage.getItem('modMusic') === 'on') {
    start();
    document.addEventListener('click', function once(e) {
      if (e.target !== b && a.paused && localStorage.getItem('modMusic') === 'on') start();
      document.removeEventListener('click', once);
    });
  }
  document.querySelectorAll('.potm video').forEach(function (v) {
    v.addEventListener('play', function () { if (!a.paused) { a.pause(); show(false); } });
  });
})();
</script>""" % MUSIC_VOLUME)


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
