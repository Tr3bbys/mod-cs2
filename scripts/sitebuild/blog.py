"""Player blogs: each player's About section and posts, written by the player and posted once
Treb approves. Stored as plain files under scripts/sitebuild/blog/<slug>/:

    about.md, about.webp (optional)
    <YYYY-MM-DD>-<n>/post.md   first line "# Title", then the text
    <YYYY-MM-DD>-<n>/1.webp ... up to 6 photos

The players' words are kept as they wrote them, but never treated as HTML."""
from __future__ import annotations

import datetime
import re

from . import pagehead
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Callable

BLOG_DIR = Path(__file__).parent / "blog"
_FOLDER = re.compile(r"^(\d{4})-(\d{2})-(\d{2})-(\d+)$")
_PHOTO = re.compile(r"^(\d+)\.webp$")


@dataclass
class Post:
    slug: str
    folder: str
    title: str
    date: datetime.date
    text: str
    photos: list[str] = field(default_factory=list)


def text_to_html(text: str) -> str:
    """A blank line starts a new paragraph; a single line break stays a line break."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text.replace("\r\n", "\n")) if p.strip()]
    return "".join("<p>" + "<br>".join(escape(line) for line in p.split("\n")) + "</p>" for p in paras)


def _photos(folder: Path) -> list[str]:
    found = [(int(m.group(1)), f.name) for f in folder.iterdir() if (m := _PHOTO.match(f.name))]
    return [name for _, name in sorted(found)]


def load_about(slug: str, blog_dir: Path = BLOG_DIR) -> tuple[str, str | None] | None:
    f = blog_dir / slug / "about.md"
    if not f.exists() or not f.read_text(encoding="utf-8").strip():
        return None
    photo = "about.webp" if (blog_dir / slug / "about.webp").exists() else None
    return f.read_text(encoding="utf-8").strip(), photo


def load_posts(slug: str, blog_dir: Path = BLOG_DIR) -> list[Post]:
    root = blog_dir / slug
    if not root.is_dir():
        return []
    posts = []
    for d in root.iterdir():
        m = _FOLDER.match(d.name)
        if not d.is_dir() or not m or not (d / "post.md").exists():
            continue
        lines = (d / "post.md").read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
        title = lines[0].lstrip("#").strip() if lines and lines[0].startswith("#") else ""
        body = "\n".join(lines[1:] if title else lines).strip()
        y, mo, dd, n = (int(x) for x in m.groups())
        posts.append((datetime.date(y, mo, dd), n, Post(slug, d.name, title or "Untitled", datetime.date(y, mo, dd),
                                                        body, _photos(d))))
    return [p for _, _, p in sorted(posts, key=lambda t: (t[0], t[1]), reverse=True)]


def nice_date(d: datetime.date) -> str:
    return f"{d.day} {d.strftime('%b %Y')}"


def _summary(text: str, n: int = 160) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= n else flat[:n].rsplit(" ", 1)[0] + "..."


def profile_html(player: dict, base: str, blog_dir: Path = BLOG_DIR,
                 fold: Callable[[str], str] = lambda s: s) -> str:
    """The About and posts sections for a player's page (each passed through fold), and the
    Write a post button. Sections with nothing in them are left out."""
    slug, name = player["slug"], escape(player["name"])
    by = f'<p class="small blogby">Written by {name}.</p>'
    out = []
    about = load_about(slug, blog_dir)
    if about:
        text, photo = about
        pic = (f'<img class="aboutpic" src="{base}assets/blog/{slug}/{photo}" alt="" loading="lazy">'
               if photo else "")
        out.append(fold(f'<section class="blog"><h2>About {name}</h2>{by}<div class="about">{pic}'
                        f'{text_to_html(text)}</div></section>'))
    posts = load_posts(slug, blog_dir)
    if posts:
        items = []
        for p in posts:
            thumb = (f'<img src="{base}assets/blog/{slug}/{p.folder}/{p.photos[0]}" alt="" loading="lazy">'
                     if p.photos else "")
            items.append(f'<li><a class="postcard" href="{slug}/posts/{p.folder}.html">{thumb}<span>'
                         f'<b>{escape(p.title)}</b><span class="small">{nice_date(p.date)}</span>'
                         f'<span class="postsum">{escape(_summary(p.text))}</span></span></a></li>')
        out.append(fold(f'<section class="blog"><h2>Posts by {name} ({len(posts)})</h2>{by}'
                        f'<ul class="postlist">{"".join(items)}</ul></section>'))
    out.append(f'<p class="blogwrite"><a class="btn" href="{base}write.html?p={slug}">Write a post</a></p>')
    return "".join(out)


def all_posts(roster: list[dict], blog_dir: Path = BLOG_DIR) -> list[tuple[dict, Post]]:
    """Every player's posts together, newest first (two on the same day: the later one first)."""
    found = [(pl, p) for pl in roster for p in load_posts(pl["slug"], blog_dir)]
    return sorted(found, key=lambda t: (t[1].date, int(t[1].folder.rsplit("-", 1)[1])), reverse=True)


def index_body(roster: list[dict], base: str, blog_dir: Path = BLOG_DIR) -> str:
    """The Blog page: every post as a card with who wrote it, newest first."""
    from . import pagehead
    head = pagehead.page_head("Blog", "write", (
        "<p>Every post from the five of us in one place, newest first. Each post also sits on the "
        "writer's own player page.</p>"), base)
    posts = all_posts(roster, blog_dir)
    if not posts:
        return (head + '<section class="blog"><p>No posts yet. Be the first: '
                f'<a class="btn" href="{base}write.html">Write a post</a></p></section>')
    items = []
    for pl, p in posts:
        slug = pl["slug"]
        thumb = (f'<img src="{base}assets/blog/{slug}/{p.folder}/{p.photos[0]}" alt="" loading="lazy">'
                 if p.photos else "")
        items.append(f'<li><a class="postcard" href="{base}players/{slug}/posts/{p.folder}.html">{thumb}<span>'
                     f'<b>{escape(p.title)}</b><span class="small">By {escape(pl["name"])}, {nice_date(p.date)}'
                     f'</span><span class="postsum">{escape(_summary(p.text))}</span></span></a></li>')
    return (head + f'<section class="blog"><ul class="postlist">{"".join(items)}</ul>'
            f'<p class="blogwrite"><a class="btn" href="{base}write.html">Write a post</a></p></section>')


def post_id(slug: str, post: Post) -> str:
    """The name to quote when asking Treb to change or remove a post."""
    return f"{slug}-{post.folder}"


def post_body(player: dict, post: Post, base: str) -> str:
    """The body of a post's own page."""
    slug, name = player["slug"], escape(player["name"])
    pics = "".join(f'<a href="{base}assets/blog/{slug}/{post.folder}/{ph}"><img src="{base}assets/blog/{slug}/'
                   f'{post.folder}/{ph}" alt="" loading="lazy"></a>' for ph in post.photos)
    return (f'<article class="prose post"><h1>{escape(post.title)}</h1>'
            f'<p class="small blogby">Written by {name}, {nice_date(post.date)}.</p>'
            f'{text_to_html(post.text)}'
            + (f'<div class="postpics">{pics}</div>' if pics else "")
            + f'<p><a href="{base}players/{slug}.html">Back to {name}\'s page</a></p>'
            f'<p class="small postid">Post ID: {escape(post_id(slug, post))}</p></article>')


# ---- The writing page ----
# Only a scrambled copy of the team code is kept: PBKDF2-SHA256 of the code in lower case with
# spaces removed, salted and run many rounds so each guess at the code is slow to check.
# To change the code: hashlib.pbkdf2_hmac("sha256", code, SALT, ROUNDS).hex(), put it here, rebuild.
TEAM_CODE_SALT = "mod-pro-hl-team-v1"
TEAM_CODE_ROUNDS = 300_000
TEAM_CODE_HASH = "62ee43626a4256380ef6196f2362c75cd27edd56e12f6d157f7dcb212f6f2c52"


def write_body(roster: list[dict], base: str) -> str:
    """write.html: team code, who you are, write, add photos, preview, send to Treb."""
    shirts = "".join(
        f'<button type="button" class="shirtpick pc-{escape(p["slug"])}" data-slug="{escape(p["slug"])}" '
        f'data-name="{escape(p["name"])}"><img src="{base}assets/shirts/{escape(p["slug"])}-small.webp" alt="">'
        f'<span>{escape(p["name"])}</span></button>' for p in roster)
    head = pagehead.page_head("Write a post", "write", "<p>Write a post or your About section for your page. "
                              "It goes to the admin, and it's live once they approve it.</p>", base)
    return head + f"""
<section class="writecard" id="gate"><h2>Team code</h2>
<p>Enter the team code to start. You only need to do this once on this device.</p>
<input id="bcode" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Team code">
<button type="button" class="btn" id="bgo">Continue</button><p class="writemsg" id="bgatemsg" role="status"></p></section>
<section class="writecard bstep" hidden><h2>Who are you?</h2><div class="shirtpicks">{shirts}</div></section>
<section class="writecard bstep" hidden><h2>What are you writing?</h2>
<div class="kindpick"><label><input type="radio" name="bkind" value="post" checked> A new post</label>
<label><input type="radio" name="bkind" value="about"> My About section</label></div>
<label class="field" id="btitlerow">Title<input id="btitle" maxlength="120" autocomplete="off"></label>
<label class="field">Your words<textarea id="btext" rows="12"></textarea></label>
<p class="small">Leave a blank line to start a new paragraph. Your draft is saved on this device as you type.</p></section>
<section class="writecard bstep" hidden><h2>Photos</h2>
<p class="small">Up to 6. Only post photos of yourself, or of people who are happy to be on the site.</p>
<label class="btn ghost" for="bphotos">Add photos</label>
<input id="bphotos" type="file" accept="image/*" multiple hidden><div class="photopreview" id="bthumbs"></div></section>
<section class="writecard bstep" hidden><h2>Check and send</h2>
<button type="button" class="btn ghost" id="bprevbtn">Preview</button>
<div class="writepreview" id="bpreview" hidden></div>
<button type="button" class="btn big" id="bsend">Send to admin</button>
<p class="writemsg" id="bsendmsg" role="status"></p>
<button type="button" class="btn ghost" id="bnew" hidden>Start a new post</button></section>
<script>
(function () {{
  var HASH = "{TEAM_CODE_HASH}", SALT = "{TEAM_CODE_SALT}", ROUNDS = {TEAM_CODE_ROUNDS}, MAX = 6;
  // Saving on this device can be blocked (some privacy settings); the page still works without it.
  var store = {{
    get: function (k) {{ try {{ return localStorage.getItem(k); }} catch (e) {{ return null; }} }},
    set: function (k, v) {{ try {{ localStorage.setItem(k, v); }} catch (e) {{}} }},
    del: function (k) {{ try {{ localStorage.removeItem(k); }} catch (e) {{}} }}
  }};
  var $ = function (id) {{ return document.getElementById(id); }};
  var photos = [], slug = "", name = "";
  function esc(s) {{ return s.replace(/[&<>"']/g, function (c) {{
    return {{"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}}[c]; }}); }}
  function paras(t) {{ return t.replace(/\\r\\n/g, "\\n").split(/\\n\\s*\\n/).map(function (p) {{ return p.trim(); }})
    .filter(Boolean).map(function (p) {{ return "<p>" + p.split("\\n").map(esc).join("<br>") + "</p>"; }}).join(""); }}
  function kind() {{ return document.querySelector('input[name="bkind"]:checked').value; }}
  async function scramble(s) {{
    var enc = new TextEncoder();
    var key = await crypto.subtle.importKey("raw", enc.encode(s), "PBKDF2", false, ["deriveBits"]);
    var b = await crypto.subtle.deriveBits({{name: "PBKDF2", hash: "SHA-256", salt: enc.encode(SALT), iterations: ROUNDS}}, key, 256);
    return Array.from(new Uint8Array(b)).map(function (x) {{ return x.toString(16).padStart(2, "0"); }}).join("");
  }}
  function open() {{ $("gate").hidden = true; document.querySelectorAll(".bstep").forEach(function (s) {{ s.hidden = false; }}); }}
  if (store.get("modblogok") === HASH) open();
  async function tryCode() {{
    var v = $("bcode").value.toLowerCase().replace(/\\s+/g, "");
    if (!v) return;
    if (!window.crypto || !crypto.subtle) {{ $("bgatemsg").textContent = "Open this page on www.pro-hl.com to use it."; return; }}
    $("bgatemsg").textContent = "Checking...";
    if (await scramble(v) === HASH) {{ store.set("modblogok", HASH); $("bgatemsg").textContent = ""; open();
      if (window.modLockKey) modLockKey(v).catch(function () {{}}); }}
    else $("bgatemsg").textContent = "That code isn't right. Ask the admin for it.";
  }}
  $("bgo").addEventListener("click", tryCode);
  $("bcode").addEventListener("keydown", function (e) {{ if (e.key === "Enter") tryCode(); }});
  function pick(s) {{
    document.querySelectorAll(".shirtpick").forEach(function (b) {{
      var on = b.dataset.slug === s; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on);
      if (on) {{ slug = s; name = b.dataset.name; }} }});
    save();
  }}
  document.querySelectorAll(".shirtpick").forEach(function (b) {{ b.addEventListener("click", function () {{ pick(b.dataset.slug); }}); }});
  function showKind() {{ $("btitlerow").hidden = kind() === "about"; }}
  document.querySelectorAll('input[name="bkind"]').forEach(function (r) {{ r.addEventListener("change", function () {{ showKind(); save(); }}); }});
  function save() {{ store.set("modblogdraft", JSON.stringify({{slug: slug, kind: kind(), title: $("btitle").value, text: $("btext").value}})); }}
  ["btitle", "btext"].forEach(function (id) {{ $(id).addEventListener("input", save); }});
  try {{
    var d = JSON.parse(store.get("modblogdraft") || "null");
    if (d) {{ $("btitle").value = d.title || ""; $("btext").value = d.text || "";
      var r = document.querySelector('input[name="bkind"][value="' + (d.kind === "about" ? "about" : "post") + '"]'); if (r) r.checked = true;
      if (d.slug) pick(d.slug); }}
  }} catch (e) {{}}
  var want = new URLSearchParams(location.search).get("p");
  if (want && document.querySelector('.shirtpick[data-slug="' + want + '"]')) pick(want);
  showKind();
  function thumbs() {{
    $("bthumbs").innerHTML = "";
    photos.forEach(function (f, i) {{
      var w = document.createElement("div"), im = document.createElement("img"), x = document.createElement("button");
      im.src = URL.createObjectURL(f); im.alt = ""; x.type = "button"; x.textContent = "Remove";
      x.addEventListener("click", function () {{ photos.splice(i, 1); thumbs(); }});
      w.appendChild(im); w.appendChild(x); $("bthumbs").appendChild(w);
    }});
  }}
  $("bphotos").addEventListener("change", function () {{
    var added = Array.from(this.files), room = MAX - photos.length;
    photos = photos.concat(added.slice(0, room)); this.value = ""; thumbs();
    $("bsendmsg").textContent = added.length > room ? "Only 6 photos fit, so the rest were left out." : "";
  }});
  function problem() {{
    if (!slug) return "Tap your shirt first.";
    if (kind() === "post" && !$("btitle").value.trim()) return "Give your post a title.";
    if (!$("btext").value.trim()) return "Write something first.";
    return "";
  }}
  function message() {{
    var who = "MOD " + (kind() === "post" ? "blog post" : "About section") + " from " + name + "\\nType: " + (kind() === "post" ? "Post" : "About");
    if (kind() === "post") who += "\\nTitle: " + $("btitle").value.trim();
    return who + "\\n\\n" + $("btext").value.trim();
  }}
  $("bprevbtn").addEventListener("click", function () {{
    var p = problem(); if (p) {{ $("bsendmsg").textContent = p; return; }}
    var h = kind() === "post" ? "<h3>" + esc($("btitle").value.trim()) + "</h3>" : "<h3>About " + esc(name) + "</h3>";
    $("bpreview").innerHTML = h + '<p class="small">Written by ' + esc(name) + ".</p>" + paras($("btext").value)
      + photos.map(function (f) {{ return '<img src="' + URL.createObjectURL(f) + '" alt="">'; }}).join("");
    $("bpreview").hidden = false; $("bsendmsg").textContent = "";
  }});
  var canShare = !!navigator.share;
  if (!canShare) $("bsend").textContent = "Copy post";
  // The draft stays until they start a new post: some apps drop the words when photos go with them.
  function done(extra) {{
    $("bsendmsg").textContent = "Sent. Waiting for the admin's approval." + (extra ? " " + extra : "");
    $("bnew").hidden = false;
  }}
  $("bnew").addEventListener("click", function () {{
    $("btitle").value = ""; $("btext").value = ""; photos = []; thumbs(); $("bpreview").hidden = true;
    $("bsendmsg").textContent = ""; $("bnew").hidden = true; save();
  }});
  async function quietCopy(t) {{ try {{ await navigator.clipboard.writeText(t); return true; }} catch (e) {{ return false; }} }}
  async function copy() {{
    var t = message();
    try {{ await navigator.clipboard.writeText(t); }}
    catch (e) {{ var a = document.createElement("textarea"); a.value = t; document.body.appendChild(a); a.select();
      var ok = document.execCommand("copy"); a.remove(); if (!ok) {{ $("bsendmsg").textContent = "Couldn't copy. Select your words and copy them yourself."; return; }} }}
    $("bsendmsg").textContent = "Copied. Paste it into your chat with the admin" + (photos.length ? " and attach your photos." : ".")
      + " It's live once he approves it.";
    $("bnew").hidden = false;
  }}
  $("bsend").addEventListener("click", async function () {{
    var p = problem(); if (p) {{ $("bsendmsg").textContent = p; return; }}
    if (!canShare) return copy();
    var data = {{title: "MOD blog: " + name, text: message()}};
    var withFiles = photos.length && navigator.canShare && navigator.canShare({{files: photos}});
    if (withFiles) data.files = photos;
    var copied = withFiles ? await quietCopy(data.text) : false;
    try {{
      await navigator.share(data);
      done(photos.length && !withFiles ? "Now attach your photos in the same chat."
        : copied ? "If your words didn't come through with the photos, paste them into the same chat. They're copied ready." : "");
    }} catch (e) {{
      if (e && e.name === "AbortError") {{ $("bsendmsg").textContent = "Not sent yet."; return; }}
      copy();
    }}
  }});
}})();
</script>"""
