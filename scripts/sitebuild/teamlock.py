"""Team only pages: the page content is scrambled with the team code at build time.

Opponents see a code box and a block of scrambled text. Only someone with the team code
can turn it back into the page, in their own browser. The code itself is never written
into the site or the repo: the build reads it from the MOD_TEAM_CODE setting or from
reports/team_code.txt, which stays on Treb's computer.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import secrets
from html import escape
from pathlib import Path

from . import blog

LOCK_SALT = "mod-pro-hl-lock-v1"
LOCK_ROUNDS = 300_000
TEAM_PAGES = ("caller.html", "practice.html", "playbook.html")
LOCKED_DESC = "Team only. Enter the team code to open this page."


def _normalise(code: str) -> str:
    return re.sub(r"\s+", "", code).lower()


def team_code(root: Path) -> str:
    """The team code, checked against the scrambled copy the writing page uses."""
    code = os.environ.get("MOD_TEAM_CODE")
    f = Path(root) / "reports" / "team_code.txt"
    if not code and f.is_file():
        code = f.read_text(encoding="utf-8")
    if not code:
        raise ValueError("No team code: set MOD_TEAM_CODE or put it in reports/team_code.txt")
    code = _normalise(code)
    check = hashlib.pbkdf2_hmac("sha256", code.encode(), blog.TEAM_CODE_SALT.encode(),
                                blog.TEAM_CODE_ROUNDS).hex()
    if check != blog.TEAM_CODE_HASH:
        raise ValueError("That team code doesn't match the one the writing page checks for")
    return code


def lock_key(code: str) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", _normalise(code).encode(), LOCK_SALT.encode(), LOCK_ROUNDS, 32)


# Shared by the lock pages and the writing page: turns the code into the key and keeps it on the device.
KEY_JS = (
    "async function modLockKey(code){var e=new TextEncoder();"
    "var k=await crypto.subtle.importKey('raw',e.encode(code),'PBKDF2',false,['deriveBits']);"
    f"var b=await crypto.subtle.deriveBits({{name:'PBKDF2',hash:'SHA-256',salt:e.encode('{LOCK_SALT}'),"
    f"iterations:{LOCK_ROUNDS}}},k,256);"
    "var s='';new Uint8Array(b).forEach(function(x){s+=String.fromCharCode(x)});"
    "try{localStorage.setItem('modteamkey',btoa(s))}catch(err){}return btoa(s)}"
)

UNLOCK_JS = """<script>
(function(){
  var box=document.getElementById('teamlock'),data=document.getElementById('lockdata'),out=document.getElementById('lockedbody');
  var msg=document.getElementById('lmsg'),input=document.getElementById('lcode');
  function bytes(b64){var s=atob(b64),a=new Uint8Array(s.length);for(var i=0;i<s.length;i++)a[i]=s.charCodeAt(i);return a}
  function get(k){try{return localStorage.getItem(k)}catch(e){return null}}
  async function unscramble(keyB64,iv,ct){
    var key=await crypto.subtle.importKey('raw',bytes(keyB64),'AES-GCM',false,['decrypt']);
    return new TextDecoder().decode(await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes(iv)},key,bytes(ct)));
  }
  async function open(keyB64){
    var plain=await unscramble(keyB64,data.dataset.iv,data.textContent);
    // Replays and other team files are scrambled the same way: they open with the key this page used.
    window.modUnscramble=function(iv,ct){return unscramble(keyB64,iv,ct)};
    out.innerHTML=plain;
    out.querySelectorAll('script').forEach(function(old){
      if(old.type&&old.type!=='text/javascript')return;
      var s=document.createElement('script');s.textContent=old.textContent;old.replaceWith(s)});
    box.hidden=true;
    if(location.hash){var t=document.getElementById(location.hash.slice(1));if(t)t.scrollIntoView()}
  }
  if(!window.crypto||!crypto.subtle){msg.textContent='This browser can\\'t open team pages. Try Chrome, Edge or Safari.';return}
  var saved=get('modteamkey');
  if(saved)open(saved).catch(function(){try{localStorage.removeItem('modteamkey')}catch(e){}});
  async function go(){
    var v=input.value.toLowerCase().replace(/\\s+/g,'');if(!v)return;
    msg.textContent='Checking...';
    try{var k=await modLockKey(v);await open(k);msg.textContent='';
      try{localStorage.setItem('modblogok','""" + blog.TEAM_CODE_HASH + """')}catch(e){}}
    catch(e){try{localStorage.removeItem('modteamkey')}catch(x){}msg.textContent='That code isn\\'t right. Ask the admin for it.'}
  }
  document.getElementById('lgo').addEventListener('click',go);
  input.addEventListener('keydown',function(e){if(e.key==='Enter')go()});
})();
</script>"""


def _encrypt(plain: str, code: str) -> tuple[str, str]:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    iv = secrets.token_bytes(12)
    ct = AESGCM(lock_key(code)).encrypt(iv, plain.encode("utf-8"), None)
    return base64.b64encode(iv).decode(), base64.b64encode(ct).decode()


def lock_page(page: str, code: str) -> str:
    """Swap a finished page's <main> content for a code box and the scrambled content."""
    start, end = page.index("<main>") + len("<main>"), page.index("</main>")
    iv, ct = _encrypt(page[start:end], code)
    gate = (
        '<section class="locked" id="teamlock"><h2>Team only</h2>'
        "<p>This page is for the MOD team. Enter the team code to open it. "
        "You only need to do this once on each device.</p>"
        '<p class="lockrow"><label for="lcode">Team code</label>'
        '<input id="lcode" type="password" autocomplete="off" autocapitalize="off" spellcheck="false">'
        '<button id="lgo" type="button" class="btn">Open</button></p>'
        '<p id="lmsg" class="small" role="status"></p></section>'
        '<div id="lockedbody"></div>'
        f'<script type="application/octet-stream" id="lockdata" data-iv="{iv}">{ct}</script>'
        f"<script>{KEY_JS}</script>{UNLOCK_JS}"
    )
    page = page[:start] + gate + page[end:]
    for attr in ('name="description"', 'property="og:description"'):
        page = re.sub(rf'(<meta {attr} content=")[^"]*(")', lambda m: m.group(1) + escape(LOCKED_DESC) + m.group(2), page)
    return page.replace("<head>", '<head><meta name="robots" content="noindex">', 1)


def lock_site(out: Path, code: str) -> None:
    """Scramble the Team pages and the round replay files in a finished site."""
    out = Path(out)
    for name in TEAM_PAGES:
        f = out / name
        if f.is_file():
            f.write_text(lock_page(f.read_text(encoding="utf-8"), code), encoding="utf-8")
    for js in sorted((out / "assets" / "replays").glob("*.js")):
        text = js.read_text(encoding="utf-8")
        payload = text[text.index("]=") + 2:].rstrip().rstrip(";")
        iv, ct = _encrypt(payload, code)
        js.with_suffix(".txt").write_text(f"{iv}.{ct}", encoding="utf-8")
        js.unlink()
    # Playbook boards: the picture itself is scrambled, so it only opens with the team code.
    for pic in sorted((out / "assets" / "playbook").glob("*.webp")):
        iv, ct = _encrypt("data:image/webp;base64," + base64.b64encode(pic.read_bytes()).decode(), code)
        pic.with_suffix(".txt").write_text(f"{iv}.{ct}", encoding="utf-8")
        pic.unlink()
