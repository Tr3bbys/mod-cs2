"""Save a player's blog post or About section once Treb has approved it.

    python scripts/add_post.py <slug> post  --title "My first clutch" --text-file post.txt --photo a.jpg --photo b.jpg
    python scripts/add_post.py <slug> about --text-file about.txt [--photo me.jpg]

Photos are shrunk to 1600 px on the long side, turned the right way up, and saved as WebP
with all hidden data dropped (including where the photo was taken). Then run build_site.py.
"""
from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sitebuild.blog import BLOG_DIR  # noqa: E402
from sitebuild.data import load_roster  # noqa: E402

MAX_PHOTOS = 6
MAX_SIDE = 1600


def _slugs() -> set[str]:
    return {p["slug"] for p in load_roster(ROOT / "team.json")}


def _check(slug: str, photos: list[Path]) -> None:
    if slug not in _slugs():
        raise ValueError(f"{slug!r} is not one of our players")
    if len(photos) > MAX_PHOTOS:
        raise ValueError(f"At most {MAX_PHOTOS} photos a post, got {len(photos)}")


def shrink_photo(src: Path, dest: Path) -> None:
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        clean = Image.new("RGB", im.size)
        clean.paste(im.convert("RGB"))          # a fresh image carries no metadata at all
    dest.parent.mkdir(parents=True, exist_ok=True)
    clean.save(dest, "WEBP", quality=82, method=6)


def save_post(slug: str, title: str, text: str, photos: list[Path], when: datetime.date,
              blog_dir: Path = BLOG_DIR) -> Path:
    _check(slug, photos)
    n = 1
    while (blog_dir / slug / f"{when.isoformat()}-{n}").exists():
        n += 1
    folder = blog_dir / slug / f"{when.isoformat()}-{n}"
    folder.mkdir(parents=True)
    (folder / "post.md").write_text(f"# {title.strip()}\n\n{text.strip()}\n", encoding="utf-8")
    for i, p in enumerate(photos, 1):
        shrink_photo(Path(p), folder / f"{i}.webp")
    return folder


def save_about(slug: str, text: str, photo: Path | None, blog_dir: Path = BLOG_DIR) -> Path:
    _check(slug, [photo] if photo else [])
    folder = blog_dir / slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "about.md").write_text(text.strip() + "\n", encoding="utf-8")
    if photo:
        shrink_photo(Path(photo), folder / "about.webp")
    elif (folder / "about.webp").exists():
        (folder / "about.webp").unlink()
    return folder


def main() -> int:
    ap = argparse.ArgumentParser(description="Save an approved blog post or About section.")
    ap.add_argument("slug")
    ap.add_argument("kind", choices=["post", "about"])
    ap.add_argument("--title", default="")
    ap.add_argument("--text-file", required=True, type=Path)
    ap.add_argument("--photo", action="append", type=Path, default=[])
    ap.add_argument("--date", type=datetime.date.fromisoformat, default=datetime.date.today())
    a = ap.parse_args()
    text = a.text_file.read_text(encoding="utf-8")
    if a.kind == "post":
        if not a.title.strip():
            ap.error("a post needs --title")
        print(save_post(a.slug, a.title, text, a.photo, a.date))
    else:
        print(save_about(a.slug, text, a.photo[0] if a.photo else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
