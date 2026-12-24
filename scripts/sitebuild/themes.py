"""Site themes: Dust2 (the default) plus a theme per map and a dark, gritty Pro-HL one, plus
Night Ops (near-black with electric teal) and Retro (80s arcade). A theme only
changes colours and the background picture; it's picked from the header and remembered in the
browser (localStorage), so each visitor keeps their own choice."""
from __future__ import annotations

# (value, label). The first is the default and needs no CSS of its own.
THEMES = [
    ("dust2", "Dust2"),
    ("mirage", "Mirage"),
    ("inferno", "Inferno"),
    ("nuke", "Nuke"),
    ("ancient", "Ancient"),
    ("anubis", "Anubis"),
    ("cache", "Cache"),
    ("prohl", "Pro-HL"),
    ("nightops", "Night Ops"),
    ("retro", "Retro"),
]

# Runs in <head> before the page draws, so a saved theme shows straight away with no flash of Dust2.
HEAD_SCRIPT = ("<script>try{var t=localStorage.getItem('modtheme');"
               "if(t&&t!=='dust2')document.documentElement.setAttribute('data-theme',t);}catch(e){}</script>")


def picker_html() -> str:
    opts = "".join(f'<option value="{v}">{label}</option>' for v, label in THEMES)
    return (f'<label class="themepick"><span>Theme</span><select id="themesel" aria-label="Site theme">{opts}</select></label>'
            "<script>(function(){var s=document.getElementById('themesel');if(!s)return;"
            "s.value=document.documentElement.getAttribute('data-theme')||'dust2';"
            "s.addEventListener('change',function(){var v=s.value;"
            "if(v==='dust2')document.documentElement.removeAttribute('data-theme');"
            "else document.documentElement.setAttribute('data-theme',v);"
            "try{localStorage.setItem('modtheme',v);}catch(e){}"
            "document.dispatchEvent(new Event('modtheme'));});})();</script>")
