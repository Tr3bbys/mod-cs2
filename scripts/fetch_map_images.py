"""One-time: copy map radar images from awpy's data cache into scripts/sitebuild/maps/.

Run:  python scripts/fetch_map_images.py
Needs awpy (pip install awpy). It runs `awpy get` to download the latest
awpy-data release into ~/.awpy/<version>/, then copies the radar PNG for every
map in reports/*_stats.json. The copies are kept in git so builds don't need awpy.
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from sitebuild.data import load_matches  # noqa: E402

OUT = ROOT / "scripts" / "sitebuild" / "maps"


def main() -> int:
    awpy = Path(sys.executable).with_name("awpy.exe" if sys.platform == "win32" else "awpy")
    subprocess.run([str(awpy) if awpy.exists() else "awpy", "get"], check=True)
    releases = sorted((Path.home() / ".awpy").glob("*/radars"), key=lambda p: p.parent.name)
    if not releases:
        print("No awpy radars found. Pages will show map-name banners instead.")
        return 1
    radars = releases[-1]
    needed = sorted({m.map for m in load_matches(ROOT / "reports")})
    OUT.mkdir(parents=True, exist_ok=True)
    found, missing = [], []
    for name in needed:
        src = radars / f"{name}.png"
        if src.exists():
            shutil.copy2(src, OUT / src.name)
            found.append(name)
        else:
            missing.append(name)
    print(f"Found ({radars.parent.name}): {', '.join(found) or 'none'}")
    print(f"Missing (banner used): {', '.join(missing) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
