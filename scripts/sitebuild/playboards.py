"""Playbook boards: the drawn-up plays on the Team only Playbook page (Treb, 24 Dec 2026).

The boards live in reports/site/playbook (never pushed), listed in boards.json in the order
they're shown. The build copies each one to assets/playbook under a meaningless name, and the
team lock then scrambles it, so neither the picture nor the play's name is readable without
the team code.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from html import escape
from pathlib import Path

from . import playbook

BOARDS_DIR = playbook.PRIVATE / "playbook"
OUT_DIR = "assets/playbook"


def load(folder: Path = BOARDS_DIR) -> list[dict]:
    """The boards in show order: each has map, play, step and file (relative to the folder)."""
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


def _groups(boards: list[dict]) -> list[tuple[str, list[tuple[str, list[dict]]]]]:
    maps: list[tuple[str, list[tuple[str, list[dict]]]]] = []
    for b in boards:
        if not maps or maps[-1][0] != b["map"]:
            maps.append((b["map"], []))
        plays = maps[-1][1]
        if not plays or plays[-1][0] != b["play"]:
            plays.append((b["play"], []))
        plays[-1][1].append(b)
    return maps


def html(boards: list[dict]) -> str:
    """One section per map, one block per play, its boards in step order."""
    out = []
    for map_name, plays in _groups(boards):
        blocks = []
        for play, steps in plays:
            figs = "".join(
                f'<figure class="pbboard"><button type="button" class="pbopen" aria-label="Show {escape(play)} '
                f'{escape(s["step"])} full size"><img data-board="{OUT_DIR}/{board_id(s)}.txt" '
                f'alt="{escape(map_name)}, {escape(play)}: {escape(s["step"])}" width="1600" height="1066"></button>'
                f'<figcaption>{escape(s["step"])}</figcaption></figure>'
                for s in steps)
            blocks.append(f'<div class="pbplay"><h3>{escape(play)}</h3><div class="pbboards">{figs}</div></div>')
        out.append(f'<section class="pbmap"><h2>{escape(map_name)}</h2>{"".join(blocks)}</section>')
    return "".join(out) + _VIEWER


# Each board is fetched scrambled and opened with the key the page itself was opened with.
_VIEWER = """<dialog class="pbview" id="pbview"><button type="button" class="pbclose" aria-label="Close">&times;</button>
<img alt=""></dialog><script>
(function(){
  var view=document.getElementById('pbview'),big=view.querySelector('img');
  document.querySelectorAll('img[data-board]').forEach(function(img){
    fetch(img.dataset.board).then(function(r){return r.text()}).then(function(t){
      var p=t.trim().split('.');return window.modUnscramble(p[0],p[1])}).then(function(src){img.src=src})
      .catch(function(){img.alt='This board could not be opened.'});
    img.closest('button').addEventListener('click',function(){
      if(!img.src)return;big.src=img.src;big.alt=img.alt;view.showModal()});
  });
  view.addEventListener('click',function(){view.close()});
})();
</script>"""
