"""Playbook boards: the drawn-up plays, shown as a scrapbook you page through (Treb, 24 Dec 2026).

The boards live in reports/site/playbook (never pushed), listed in boards.json in the order
they're shown, each with a short note pulled from the board. The build copies each one to
assets/playbook under a meaningless name, and the team lock then scrambles it, so neither the
picture nor the play's name is readable without the team code.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from html import escape
from pathlib import Path

from . import playbook, scribbles

BOARDS_DIR = playbook.PRIVATE / "playbook"
OUT_DIR = "assets/playbook"


def load(folder: Path = BOARDS_DIR) -> list[dict]:
    """The boards in show order: each has map, play, step, note and file (relative to the folder)."""
    f = Path(folder) / "boards.json"
    if not f.is_file():
        return []
    boards = json.loads(f.read_text(encoding="utf-8"))
    for b in boards:
        b["path"] = Path(folder) / b["file"]
        if not b["path"].is_file():
            raise FileNotFoundError(f"Playbook board missing: {b['path']}")
    return boards


def board_id(board: dict) -> str:
    key = f'{board["map"]}|{board["play"]}|{board["step"]}|{board["file"]}'
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def write(boards: list[dict], out: Path) -> None:
    """Copy the boards into the site, ready for the team lock to scramble."""
    folder = Path(out) / OUT_DIR
    folder.mkdir(parents=True, exist_ok=True)
    for b in boards:
        shutil.copyfile(b["path"], folder / f"{board_id(b)}.webp")


def _map_bg(map_name: str) -> str | None:
    short = map_name.lower().replace(" ", "")
    bg = Path(__file__).resolve().parent / "assets" / "bg"
    for name in (f"{short}.jpg", f"{short}_1.jpg"):
        if (bg / name).is_file():
            return name
    return None


# Hand-drawn bits for the margins, taken in turn so neighbouring pages differ.
_DOODLES = [
    '<svg class="sbdood" viewBox="0 0 200 30" style="left:14%;bottom:5%;width:40%"><path d="M4 18 q40 -10 90 -2 '
    't100 -4 M10 26 q50 -8 120 -3" stroke="#c8352b" stroke-width="3"/></svg>',
    '<svg class="sbdood" viewBox="0 0 120 80" style="right:6%;bottom:3%;width:15%"><g stroke="#1d2a4a" '
    'stroke-width="3"><circle cx="40" cy="45" r="18"/><circle cx="65" cy="35" r="22"/><circle cx="88" cy="48" r="16"/>'
    '</g></svg>',
    '<svg class="sbdood" viewBox="0 0 100 100" style="right:7%;top:5%;width:12%"><path d="M50 8 l11 28 30 2 -23 19 '
    '8 29 -26 -16 -26 16 8 -29 -23 -19 30 -2 z" stroke="#c8352b" stroke-width="3"/></svg>',
    '<svg class="sbdood" viewBox="0 0 100 100" style="right:7%;bottom:3%;width:11%"><g stroke="#c8352b" '
    'stroke-width="3"><circle cx="50" cy="50" r="40"/><path d="M30 60 q20 18 40 0"/><circle cx="36" cy="40" r="3"/>'
    '<circle cx="64" cy="40" r="3"/></g></svg>',
    '<svg class="sbdood" viewBox="0 0 100 60" style="right:7%;bottom:4%;width:16%"><path d="M8 40 q20 -30 40 -8 '
    't40 -14" stroke="#1d2a4a" stroke-width="3"/><path d="M78 10 l12 8 -12 8" stroke="#1d2a4a" stroke-width="3"/></svg>',
]
_CROSSHAIR = ('<svg class="sbdood" viewBox="0 0 120 120" style="right:10%;top:26%;width:26%"><g stroke="#c8352b" '
              'stroke-width="3"><circle cx="60" cy="60" r="38"/><line x1="60" y1="8" x2="60" y2="34"/>'
              '<line x1="60" y1="86" x2="60" y2="112"/><line x1="8" y1="60" x2="34" y2="60"/>'
              '<line x1="86" y1="60" x2="112" y2="60"/><circle cx="60" cy="60" r="3"/></g></svg>')
_TILTS = ["-2deg", "1.5deg", "-1deg", "2deg", "-1.5deg"]


def _who_page(map_name: str, spot: dict, n: int) -> str:
    """Where each of us stood 20 seconds into the round on this map, most common spot, from our recent games."""
    def col(side):
        rows = "".join(f"<div><b>{escape(name)}</b>{escape(place)}, {c} of {of} rounds</div>" for name, place, c, of in spot.get(side, []))
        return f'<div class="sbwho sbwho{side.lower()} sbhand"><div class="sbmarker">{side}</div>{rows}</div>'
    return (f'<div class="sbpaper"><div class="sbmargin"></div>'
            f'<div class="sbhead sbmarker">{escape(map_name)}: who goes where<small>where we stood 20 seconds in, '
            f'last {spot["games"]} games here</small></div>' + col("CT") + col("T")
            + f'<div class="sbscr sbscr-wide sbwhoscr">{scribbles.MOD_LOGO}</div><span class="sbpno sbhand">{n}</span></div>')


def _pages(boards: list[dict], roster: list[dict], spots: dict | None = None) -> list[str]:
    spots = spots or {}
    pages = [
        '<div class="sbcover"><div class="sbtitle"><b>PLAYBOOK</b><i>Back for Glory</i></div>'
        '<img class="sblogo" src="assets/logo.png" alt="MOD">'
        '<span class="sbsticker sbteam">TEAM ONLY</span><span class="sbsticker sbwarn">NO PEEKING!</span></div>',
        '<div class="sbpaper"><div class="sbmargin"></div>'
        '<div class="sbhead sbmarker">Property of MOD<small>if found, return to the bomb site</small></div>'
        '<div class="sbnames sbhand">' + "".join(f"<div>{escape(p['name'])}</div>" for p in roster) + "</div>"
        + _CROSSHAIR + '<div class="sbnote sbhand">Trade your mate. Call it, then do it. GG.</div>' + _DOODLES[4]
        + "</div>",
    ]
    n = 0
    seen: list[str] = []
    for b in boards:
        if b["map"] not in seen:
            seen.append(b["map"])
            plays = list(dict.fromkeys(x["play"] for x in boards if x["map"] == b["map"]))
            bg = _map_bg(b["map"])
            photo = (f'<div class="sbpolaroid"><span class="sbtape"></span><img src="assets/bg/{bg}" alt="{escape(b["map"])}">'
                     "<span>our map, our rules</span></div>" if bg else "")
            n += 1
            pages.append(
                f'<div class="sbpaper"><div class="sbmargin"></div><div class="mapname">{escape(b["map"])}</div>{photo}'
                '<div class="sbcontents sbhand">' + "".join(f"<div>{escape(p)}</div>" for p in plays) + "</div>"
                + _DOODLES[2] + f'<span class="sbpno sbhand">{n}</span></div>')
            if spots.get(b["map"]):
                n += 1
                pages.append(_who_page(b["map"], spots[b["map"]], n))
        n += 1
        num, _, step = b["step"].partition(" ")
        pages.append(
            f'<div class="sbpaper" style="--r:{_TILTS[n % len(_TILTS)]}"><div class="sbmargin"></div>'
            f'<div class="sbhead sbmarker">{escape(b["play"])}<small>{escape(b["step"])}</small></div>'
            f'<figure class="sbboard"><span class="sbtape sbl"></span><span class="sbtape sbr"></span>'
            f'<img data-board="{OUT_DIR}/{board_id(b)}.txt" alt="{escape(b["map"])}, {escape(b["play"])}: '
            f'{escape(b["step"])}" width="1600" height="1066"></figure>'
            f'<div class="sbnote sbhand">{escape(b.get("note", ""))}</div>'
            + "".join(scribbles.for_page(n)) + f'<span class="sbpno sbhand">{n}</span></div>')
    n += 1
    pages.append(
        '<div class="sbpaper"><div class="sbmargin"></div>'
        '<div class="sbhead sbmarker">Next map...<small>more plays coming soon</small></div>'
        '<svg class="sbdood" viewBox="0 0 200 140" style="left:22%;top:30%;width:56%"><rect x="10" y="10" width="180" '
        'height="120" rx="6" stroke="#3b3b3b" stroke-width="2.5" stroke-dasharray="6 6"/><text x="100" y="78" '
        'text-anchor="middle" class="sbsvgtext">stick it here</text></svg>'
        f'<span class="sbpno sbhand">{n}</span></div>')
    pages.append('<div class="sbcover"><div class="sbtitle sbbacktitle"><b>GG</b><i>www.Pro-HL.com</i></div></div>')
    return pages


def html(boards: list[dict], roster: list[dict] | None = None, spots: dict | None = None) -> str:
    """The scrapbook: a cover, the team page, then for each map a divider page, who goes where, and its boards."""
    pages = "".join(_pages(boards, roster or [], spots))
    return (
        '<section class="sbwrap"><div class="sbook" id="sbook" aria-label="Playbook"></div>'
        '<div class="sbcontrols"><button id="sbprev" type="button" class="btn">Back</button>'
        '<span id="sbwhere" aria-live="polite"></span><button id="sbnext" type="button" class="btn">Next</button></div>'
        f'<template id="sbpages">{pages}</template></section>' + _VIEWER)


# Pairs the pages into leaves (two pages open on wide screens, one on phones) and opens each
# scrambled board with the key the page itself was opened with.
_VIEWER = """<dialog class="pbview" id="pbview"><button type="button" class="pbclose" aria-label="Close">&times;</button>
<img alt=""></dialog><script>
(function(){
  var book=document.getElementById('sbook'),pages=[].slice.call(document.getElementById('sbpages').content.children);
  var view=document.getElementById('pbview'),big=view.querySelector('img'),opened={},at=0,leaves=[],mode='';
  function fill(){book.querySelectorAll('img[data-board]').forEach(function(img){if(opened[img.dataset.board])img.src=opened[img.dataset.board]})}
  pages.forEach(function(p){p.querySelectorAll('img[data-board]').forEach(function(img){var u=img.dataset.board;
    fetch(u).then(function(r){return r.text()}).then(function(t){var q=t.trim().split('.');return window.modUnscramble(q[0],q[1])})
      .then(function(src){opened[u]=src;fill()}).catch(function(){})})});
  function face(src,cls){var f=src?src.cloneNode(true):document.createElement('div');if(!src)f.className='sbpaper';
    f.classList.add('sbface',cls);return f}
  function build(){
    var m=book.parentNode.clientWidth>=760?'spread':'single';if(m===mode)return;
    var page=mode==='spread'?Math.max(0,at*2-1):at;mode=m;
    book.className='sbook '+mode;book.innerHTML='';leaves=[];
    var step=mode==='spread'?2:1;
    for(var i=0;i<pages.length;i+=step){var l=document.createElement('div');l.className='sbleaf';
      l.appendChild(face(pages[i],'sbfront'));l.appendChild(face(mode==='spread'?pages[i+1]:null,'sbback'));
      book.appendChild(l);leaves.push(l)}
    at=Math.min(mode==='spread'?Math.ceil(page/2):page,leaves.length-(mode==='spread'?0:1));
    leaves.forEach(function(l,i){if(i<at)l.classList.add('sbturned')});
    book.querySelectorAll('.sbboard img').forEach(function(img){img.addEventListener('click',function(e){
      e.stopPropagation();if(!img.src)return;big.src=img.src;big.alt=img.alt;view.showModal()})});
    fill();stack();
  }
  function last(){return mode==='spread'?leaves.length:leaves.length-1}
  function stack(){leaves.forEach(function(l,i){l.style.zIndex=i<at?i+1:leaves.length*2-i});
    document.getElementById('sbprev').disabled=at===0;document.getElementById('sbnext').disabled=at>=last();
    book.classList.toggle('closed',mode==='spread'&&at===0);book.classList.toggle('ended',mode==='spread'&&at===leaves.length);
    document.getElementById('sbwhere').textContent=at===0?'Cover':at>=last()?'Back cover':
      (mode==='spread'?(at===1?'Inside cover and page 1':'Pages '+(2*at-2)+' and '+(2*at-1)):(at===1?'Inside cover':'Page '+(at-1)))}
  function turn(l){l.style.zIndex=leaves.length*3;l.classList.add('sbmoving');setTimeout(function(){l.classList.remove('sbmoving')},1000)}
  function next(){if(at>=last())return;var l=leaves[at];turn(l);l.classList.add('sbturned');at++;setTimeout(stack,500)}
  function prev(){if(at===0)return;at--;var l=leaves[at];turn(l);l.classList.remove('sbturned');setTimeout(stack,500)}
  book.addEventListener('click',function(e){var r=book.getBoundingClientRect(),x=e.clientX-r.left;
    (mode==='single'?(x<r.width*0.3?prev:next):(x<r.width/2?prev:next))()});
  document.getElementById('sbnext').onclick=next;document.getElementById('sbprev').onclick=prev;
  addEventListener('keydown',function(e){if(view.open)return;if(e.key==='ArrowRight')next();if(e.key==='ArrowLeft')prev()});
  var sx=null;book.addEventListener('touchstart',function(e){sx=e.touches[0].clientX},{passive:true});
  book.addEventListener('touchend',function(e){if(sx===null)return;var dx=e.changedTouches[0].clientX-sx;sx=null;
    if(Math.abs(dx)>40){e.preventDefault();(dx<0?next:prev)()}});
  view.addEventListener('click',function(){view.close()});
  addEventListener('resize',build);build();
})();
</script>"""
