"""The home page intro: a CS2 round. The bomb is planted on a keypad, the killfeed fills with our
names, each player flashes up with their signature, then MOD WIN and the line-up. Plays once per
visit; Skip and Play again buttons; devices set to reduce motion see the finished line-up straight
away. Everything is drawn for MOD: no game art."""
from __future__ import annotations

import json
from html import escape

from . import octagon

# Kill feed weapons: plain white outlines drawn for MOD, not game art (Treb, 24 Dec 2026).
# Each player gets the weapon he has the most kills with; one we haven't drawn uses the generic rifle.
GUNS = {
    "ak47": ('0 0 120 40', '<path fill="#FFF" fill-rule="evenodd" d="'
             'M2 15 L22 12.5 L24 12 L24 22 L6 28 L2 27 Z'
             'M24 11 L56 11 L57 9 L61 9 L62 11 L62 19.5 L56 19.5 Q60 27 66 33 L59 37 Q53 29 51 19.5 L47 19.5 '
             'Q47 24 43 24.5 L44 22.5 Q45.5 21.5 45 19.5 L44 19.5 L40 32 L34 32 L37.5 19.5 L24 19.5 Z'
             'M62 12 L82 12.5 L82 18 L62 18.5 Z M62 9.5 L86 9.5 L86 11.5 L62 11.5 Z'
             'M82 13.5 L112 13.5 L112 16 L82 16 Z M103 9 L106 9 L106 13.5 L103 13.5 Z'
             'M112 12.5 L118 12.5 L118 17 L112 17 Z"/>'),
    "awp": ('0 0 140 40', '<path fill="#FFF" fill-rule="evenodd" d="'
            'M3 14 L30 14 L36 17 L36 30 L30 30 Q26 30 23 26 L10 26 L3 30 Z M13 18 L24 18 Q27 18 27 21 L27 22 L13 22 Z"/>'
            '<path fill="#FFF" d="M30 15 L72 15 L72 21 L36 21 Z M41 21 L47 21 L44 31 L38.5 31 Z M52 21 L59 21 L59 27 L52 27 Z'
            'M72 16 L100 16 L98 22 L72 22 Z M100 17.2 L130 17.2 L130 19.4 L100 19.4 Z M129 16 L136 16 L136 20.6 L129 20.6 Z'
            'M40 9 L68 9 L68 12 L40 12 Z M66 7 Q66 6 67 6 L76 6 L76 15 L67 15 Q66 15 66 14 Z M34 8 L41 8 L41 13 L34 13 Z'
            'M45 12 L48 12 L48 15 L45 15 Z M60 12 L63 12 L63 15 L60 15 Z"/>'),
}
_RIFLE_PATH = ('<path d="M2 7h30l3-3h14l2 2h11v3H50l-3 2H38l-3 7h-6l2-6H14l-4 4H4l2-5H2z" fill="#FFF"/>')


def gun_svg(weapon: str) -> str:
    if weapon in GUNS:
        box, body = GUNS[weapon]
        return f'<svg class="rgun gun-{weapon}" viewBox="{box}" aria-hidden="true">{body}</svg>'
    return f'<svg class="rgun gun-rifle" viewBox="0 0 64 18" aria-hidden="true">{_RIFLE_PATH}</svg>'


def top_weapon(matches: list, player: dict) -> str | None:
    """The weapon he has the most kills with across all our games."""
    from collections import Counter
    from .data import player_rows
    c = Counter()
    for m in matches:
        row = player_rows(m, player.get("steamids", [player.get("steamid")]))
        if row:
            c.update(row.get("kills_by_weapon") or {})
    return c.most_common(1)[0][0] if c else None


_HS = ('<svg class="rhs" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6" fill="none" stroke="#FFF" '
       'stroke-width="2"/><path d="M8 0v5M8 11v5M0 8h5M11 8h5" stroke="#FFF" stroke-width="2"/></svg>')

_JS = r"""<script>
(function(){
var root=document.querySelector('.boom');if(!root)return;
var q=function(s){return root.querySelector(s)},timers=[],iv=null,FADE_AFTER=10000,END=9600,html=document.documentElement;
html.classList.add('boomon');
function T(f,ms){timers.push(setTimeout(f,ms))}
function seen(){try{return sessionStorage.getItem('modboom')==='1'}catch(e){return false}}
function mark(){try{sessionStorage.setItem('modboom','1')}catch(e){}}
function reset(){timers.forEach(clearTimeout);timers=[];clearInterval(iv);root.classList.remove('go','done');void root.offsetWidth;
 q('.rclock').textContent='0:05';q('.rclock').classList.remove('red');q('.rscr').innerHTML='&nbsp;';
 q('.rled').classList.remove('on');q('.rsc').textContent='0';q('.breplay').style.display='none';q('.bskip').style.display='block'}
function away(){var h=root.offsetHeight;html.classList.remove('boomon');
 if(!root.animate){root.hidden=true;return}
 var a=root.animate([{opacity:1},{opacity:0}],{duration:1400,easing:'ease-in-out',fill:'forwards'});
 a.onfinish=function(){var b=root.animate([{height:h+'px'},{height:'0px'}],{duration:700,easing:'ease-in-out',fill:'forwards'});
  b.onfinish=function(){root.hidden=true}}}
function ended(){q('.bskip').style.display='none';q('.breplay').style.display='block';T(away,FADE_AFTER)}
function planted(){clearInterval(iv);q('.rclock').textContent='0:40';q('.rclock').classList.add('red');q('.rled').classList.add('on')}
function finish(){reset();mark();root.classList.add('done');planted();q('.rled').classList.remove('on');q('.rsc').textContent='1';ended()}
function play(){reset();mark();root.classList.add('go');
 var n=5,keys=root.querySelectorAll('.rkeys b'),scr=q('.rscr');
 iv=setInterval(function(){n=Math.max(0,n-1);q('.rclock').textContent='0:0'+n;if(!n)clearInterval(iv)},560);
 [2,4,8,1,6,9,0].forEach(function(k,i){T(function(){scr.textContent=new Array(i+2).join('*');keys[k].classList.add('on');
  T(function(){keys[k].classList.remove('on')},150)},1050+i*230)});
 T(planted,2800);T(function(){q('.rsc').textContent='1'},7600);T(ended,END)}
q('.breplay').addEventListener('click',play);q('.bskip').addEventListener('click',finish);
var reduce=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
if(reduce||seen())finish();else play();
})();
</script>"""


def _name(player: dict) -> str:
    return player["name"].replace("\u272a", "").strip()


def intro_html(roster: list[dict], matches: list | None = None) -> str:
    players = json.dumps([[p["slug"], octagon.signature(p)] for p in roster])
    keys = "".join(f"<b>{k}</b>" for k in "123456789*0#")
    feed = "".join(f'<div class="rkill pc-{escape(p["slug"])}" style="--i:{i}"><span class="rkn">{escape(_name(p))}</span>'
                   f"{gun_svg(top_weapon(matches or [], p) or '')}{_HS}</div>" for i, p in enumerate(roster))
    # Badges and signatures are two layers with the same timing, so every signature stays in
    # front of every badge as the players overlap (Treb, 24 Dec 2026).
    spots = "".join(f'<div class="rspot pc-{escape(p["slug"])}" style="--i:{i}"><img src="assets/player-{escape(p["slug"])}.png" '
                    f'alt=""></div>' for i, p in enumerate(roster))
    spots += "".join(f'<div class="rspot rsigs pc-{escape(p["slug"])}" style="--i:{i}"><img src="assets/player-{escape(p["slug"])}.png" '
                     f'alt=""><span class="rsig">{escape(octagon.signature(p))}</span></div>' for i, p in enumerate(roster))
    badges = "".join(f'<img src="assets/player-{escape(p["slug"])}.png" alt="">' for p in roster)
    return (
        f'<section class="boom" aria-label="MOD intro" data-players="{escape(players)}">'
        '<div class="rgrid" aria-hidden="true"></div><div class="rnoise" aria-hidden="true"></div>'
        '<div class="rbar" aria-hidden="true"><span class="rtm rmod">MOD <b class="rsc">0</b></span>'
        '<span class="rclock">0:05</span><span class="rtm ropp"><b>0</b></span></div>'
        f'<div class="rkp" aria-hidden="true"><div class="rscr">&nbsp;</div><div class="rkeys">{keys}</div><i class="rled"></i></div>'
        '<div class="rplant" aria-hidden="true">Bomb has been planted</div>'
        f'<div class="rfeed" aria-hidden="true">{feed}</div>{spots}'
        '<div class="rwin" aria-hidden="true"><span>MOD WIN</span></div>'
        f'<div class="rfin"><img class="rlogo" src="assets/logo.png" alt="MOD"><div class="rrow">{badges}</div></div>'
        '<button class="breplay" type="button">Play again</button><button class="bskip" type="button">Skip</button>'
        "</section>" + _JS
    )
