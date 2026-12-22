"""The header at the top of a page: its menu icon large on the left, then the title, intro and
'how to read it' notes beside it, shown open rather than folded away."""
import re
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

_FOLD = re.compile(r'<details class="minifold"><summary>(.*?)</summary>(.*?)</details>', re.S)


def unfold(html: str) -> str:
    """Turn a folded 'How to read it' into open text with a small label."""
    return _FOLD.sub(lambda m: f'<p class="phlab">{m.group(1)}</p>{m.group(2).strip()}', html)


def page_head(title: str, icon: str, inner: str, base: str = "") -> str:
    url = f"{base}assets/icons/{icon}.png"
    return (f'<div class="phead"><i class="ni phic" style="-webkit-mask-image:url({url});mask-image:url({url})" '
            f'aria-hidden="true"></i><div class="phtxt"><h1>{escape(title)}</h1>{unfold(inner)}</div></div>')
