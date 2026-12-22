"""The home page intro: a cartoon bomb blows a hole in a wall drawn in the theme's colours, then each
player's badge springs out and signs its name. Plays once per visit; Skip and Play again buttons;
devices set to reduce motion see the finished line-up straight away."""
from __future__ import annotations

import json
from html import escape

from . import octagon

_WALL = (
    '<svg class="bwall" aria-hidden="true" preserveAspectRatio="none"><defs>'
    '<pattern id="bw" width="96" height="48" patternUnits="userSpaceOnUse">'
    '<rect width="96" height="48" style="fill:var(--mortar)"/>'
    '<rect x="3" y="3" width="90" height="19" rx="3" style="fill:var(--brick);stroke:#111;stroke-width:2.5"/>'
    '<rect x="-45" y="27" width="90" height="19" rx="3" style="fill:var(--brick);stroke:#111;stroke-width:2.5"/>'
    '<rect x="51" y="27" width="90" height="19" rx="3" style="fill:var(--brick);stroke:#111;stroke-width:2.5"/>'
    '<path d="M8 7H60M-40 31H10M56 31H110" style="stroke:var(--hi);stroke-width:3;stroke-linecap:round"/>'
    '</pattern></defs><rect width="100%" height="100%" fill="url(#bw)"/></svg>'
)

_HOLE = (
    '<svg class="bhole" viewBox="0 0 200 140" aria-hidden="true">'
    '<path d="M100 8L118 30L146 14L144 42L186 40L162 66L192 88L152 94L164 128L126 110L104 136L84 108L46 130L54 96'
    'L10 92L42 68L14 42L56 44L52 12L82 30Z" fill="#1C0D06" stroke="#FF8A1E" stroke-width="7" stroke-linejoin="round" '
    'style="filter:drop-shadow(0 0 10px #FF7A00)"/>'
    '<path fill="#0A0A0C" stroke="#111" stroke-width="3" d="M100 30L112 48L134 40L130 60L160 66L134 78L146 104L118 92'
    'L100 112L88 90L62 104L70 80L40 70L68 60L64 38L88 46Z"/></svg>'
)

_BOMB = (
    '<div class="bbomb" aria-hidden="true"><svg viewBox="0 0 160 100"><g stroke="#111" stroke-width="4" stroke-linejoin="round">'
    '<rect x="10" y="30" width="140" height="62" rx="14" fill="#C8682F"/>'
    '<rect x="10" y="30" width="140" height="18" rx="10" fill="#E08A4A"/>'
    '<path d="M40 30V92M80 30V92M120 30V92" stroke-width="3"/>'
    '<rect x="46" y="8" width="70" height="34" rx="8" fill="#2A2D33"/>'
    '<rect x="54" y="14" width="54" height="22" rx="4" fill="#0D1A0D" stroke-width="2"/>'
    '<path d="M20 40C0 20 30 4 46 20" fill="none" stroke="#E03030" stroke-width="4"/>'
    '<path d="M140 40C160 16 128 2 116 18" fill="none" stroke="#2A7DE0" stroke-width="4"/>'
    '</g><text x="81" y="31" text-anchor="middle" class="btime">3</text><circle cx="126" cy="14" r="5" class="bled"/></svg></div>'
)

_POW = (
    '<div class="bpow" aria-hidden="true"><svg viewBox="0 0 300 200">'
    '<path d="M150 6L176 58L232 24L222 80L292 78L238 112L284 160L218 146L214 196L170 156L130 194L122 146L58 172L84 122'
    'L8 118L74 88L30 38L96 56L108 8L134 52Z" fill="#FFD400" stroke="#111" stroke-width="6" stroke-linejoin="round"/>'
    '<path d="M150 40L166 74L204 56L194 92L240 98L200 118L226 150L184 140L178 170L152 144L124 168L120 138L82 150L100 120'
    'L56 112L100 98L76 66L114 76L124 42Z" fill="#FF4B1F" stroke="#111" stroke-width="4" stroke-linejoin="round"/>'
    '<text x="150" y="124" text-anchor="middle">BOOM!</text></svg></div>'
)

_JS = r"""<script>
(function(){
var root=document.querySelector('.boom');if(!root||!root.animate)return;
var P=JSON.parse(root.dataset.players);
var q=function(s){return root.querySelector(s)},anims=[],timers=[],FADE_AFTER=10000,html=document.documentElement;
html.classList.add('boomon');
function A(el,k,o){var a=el.animate(k,o);anims.push(a);return a}
function T(f,ms){timers.push(setTimeout(f,ms))}
function seen(){try{return sessionStorage.getItem('modboom')==='1'}catch(e){return false}}
function mark(){try{sessionStorage.setItem('modboom','1')}catch(e){}}
function reset(){anims.forEach(function(a){a.cancel()});anims=[];timers.forEach(clearTimeout);timers=[];
 q('.bstage').innerHTML='';root.querySelectorAll('.brick,.puff').forEach(function(e){e.remove()});
 q('.bbomb').style.opacity=1;q('.btime').textContent='3';root.classList.remove('shake');
 q('.bhole').style.transform='';q('.breplay').style.display='none';q('.bskip').style.display='block'}
function slots(){var w=root.clientWidth*.82,n=P.length,gap=Math.min(w/n,210);return P.map(function(_,i){return (i-(n-1)/2)*gap})}
function scale(){return root.clientWidth<720?.6:.78}
function make(p){var d=document.createElement('div');d.className='bplayer pc-'+p[0];
 d.innerHTML='<img src="assets/player-'+p[0]+'.png" alt=""><span class="bsig"></span>';d.querySelector('.bsig').textContent=p[1];
 q('.bstage').appendChild(d);return d}
function logo(){var t=document.createElement('div');t.className='bteam';q('.bstage').appendChild(t);return t}
function away(){var h=root.offsetHeight;html.classList.remove('boomon');
 var a=root.animate([{opacity:1},{opacity:0}],{duration:1400,easing:'ease-in-out',fill:'forwards'});
 a.onfinish=function(){root.style.overflow='hidden';var b=root.animate([{height:h+'px'},{height:'0px'}],{duration:700,easing:'ease-in-out',fill:'forwards'});
  b.onfinish=function(){root.hidden=true}}}
function finish(){reset();mark();q('.bbomb').style.opacity=0;q('.bskip').style.display='none';q('.breplay').style.display='block';
 q('.bhole').style.transform='translate(-50%,-50%) scale(1)';
 var xs=slots(),sc=scale();
 P.forEach(function(p,i){var el=make(p);el.style.opacity=1;el.style.transform='translate('+xs[i]+'px,-30px) scale('+sc+')';
  el.querySelector('.bsig').style.clipPath='inset(0 0 0 0)'});
 logo().style.opacity=1;T(away,FADE_AFTER)}
function play(){reset();mark();
 var bomb=q('.bbomb');
 A(bomb,[{transform:'translateX(-50%) scale(1,1)'},{transform:'translateX(-50%) scale(1.08,.9)'},{transform:'translateX(-50%) scale(.95,1.08)'},{transform:'translateX(-50%) scale(1,1)'}],{duration:500,iterations:4});
 A(q('.bled'),[{opacity:1},{opacity:.15}],{duration:250,iterations:8,direction:'alternate'});
 T(function(){q('.btime').textContent='2'},700);T(function(){q('.btime').textContent='1'},1400);
 T(boom,2000)}
function boom(){var w=root.clientWidth,h=root.clientHeight;q('.bbomb').style.opacity=0;
 A(q('.bflash'),[{opacity:.95},{opacity:0}],{duration:450,easing:'ease-out'});
 root.classList.remove('shake');void root.offsetWidth;root.classList.add('shake');
 A(q('.bpow'),[{transform:'translate(-50%,-50%) scale(0) rotate(-30deg)'},{transform:'translate(-50%,-50%) scale(1.25) rotate(-8deg)',offset:.25},{transform:'translate(-50%,-50%) scale(1) rotate(-12deg)',offset:.6},{transform:'translate(-50%,-50%) scale(0) rotate(10deg)'}],{duration:1100,easing:'ease-out'});
 A(q('.bhole'),[{transform:'translate(-50%,-50%) scale(0)'},{transform:'translate(-50%,-50%) scale(1.15)',offset:.6},{transform:'translate(-50%,-50%) scale(1)'}],{duration:500,fill:'forwards',easing:'ease-out'});
 for(var i=0;i<26;i++){var b=document.createElement('div');b.className='brick';
  var sx=w/2-23+(Math.random()-.5)*w*.5,sy=h/2-11+(Math.random()-.5)*h*.4;b.style.left=sx+'px';b.style.top=sy+'px';root.appendChild(b);
  var dx=(sx-w/2+23)*1.6+(Math.random()-.5)*260,up=60+Math.random()*140,rot=(Math.random()*1080-540);
  A(b,[{transform:'translate(0,0) rotate(0) scale(.7)'},{transform:'translate('+dx*.55+'px,'+(-up)+'px) rotate('+rot*.5+'deg) scale(1)',offset:.4},{transform:'translate('+dx+'px,'+(h-sy+60)+'px) rotate('+rot+'deg) scale(1)'}],{duration:1300+Math.random()*500,easing:'cubic-bezier(.2,.6,.4,1)',fill:'forwards'})}
 for(var j=0;j<7;j++){var pf=document.createElement('div');pf.className='puff';var s=50+Math.random()*60;pf.style.width=pf.style.height=s+'px';
  pf.style.left=(w/2-s/2+(Math.random()-.5)*140)+'px';pf.style.top=(h/2-s/2+(Math.random()-.5)*80)+'px';root.appendChild(pf);
  A(pf,[{transform:'scale(.2)',opacity:1},{transform:'scale(1.3)',opacity:.9,offset:.4},{transform:'scale(1.6) translateY(-40px)',opacity:0}],{duration:1400+Math.random()*400,easing:'ease-out',fill:'forwards'})}
 var xs=slots(),sc=scale(),t0=900;
 P.forEach(function(p,i){T(function(){var el=make(p);
   A(el,[{opacity:0,transform:'translate(0,40px) scale(.1) rotate(-40deg)'},{opacity:1,transform:'translate(0,-50px) scale(1.25) rotate(8deg)',offset:.45},{opacity:1,transform:'translate(0,-20px) scale(.92) rotate(-3deg)',offset:.7},{opacity:1,transform:'translate(0,-30px) scale(1) rotate(0)'}],{duration:600,easing:'ease-out',fill:'forwards'});
   A(el.querySelector('.bsig'),[{clipPath:'inset(0 100% 0 0)'},{clipPath:'inset(0 0 0 0)'}],{duration:500,delay:450,fill:'forwards',easing:'ease-in-out'});
   T(function(){A(el,[{transform:'translate(0,-30px) scale(1)'},{transform:'translate('+xs[i]*.5+'px,-110px) scale('+(sc+.1)+')',offset:.5},{transform:'translate('+xs[i]+'px,-30px) scale('+sc+')'}],{duration:520,easing:'cubic-bezier(.3,1.5,.5,1)',fill:'forwards'})},1150)
  },t0+i*1350)});
 T(function(){A(logo(),[{opacity:0,transform:'scale(2.4) rotate(-6deg)'},{opacity:1,transform:'scale(.9) rotate(2deg)',offset:.6},{opacity:1,transform:'scale(1) rotate(0)'}],{duration:500,fill:'forwards',easing:'ease-out'});
  q('.bskip').style.display='none';q('.breplay').style.display='block';T(away,FADE_AFTER+500)},t0+P.length*1350+500)}
q('.breplay').addEventListener('click',play);q('.bskip').addEventListener('click',finish);
var reduce=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
if(reduce||seen())finish();else play();
})();
</script>"""


def intro_html(roster: list[dict]) -> str:
    players = json.dumps([[p["slug"], octagon.signature(p)] for p in roster])
    return (
        f'<section class="boom" aria-label="MOD intro" data-players="{escape(players)}">'
        + _WALL + _HOLE + _BOMB + '<div class="bflash"></div>' + _POW + '<div class="bstage"></div>'
        '<button class="breplay" type="button">Play again</button><button class="bskip" type="button">Skip</button>'
        "</section>" + _JS
    )
