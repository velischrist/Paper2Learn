"""Refresh the visual runtime from the installed, pinned frontend KaTeX package.

Run from any directory: python backend/vendor_katex.py
This copies local files only; serving visuals never depends on node_modules.
"""

import json
import re
import shutil
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
SOURCE = BACKEND.parent / "frontend" / "node_modules" / "katex"
DESTINATION = BACKEND / "app" / "vendor" / "katex"
VERSION = "0.16.47"


def main() -> None:
    version = json.loads((SOURCE / "package.json").read_text())["version"]
    if version != VERSION:
        raise SystemExit(f"Expected KaTeX {VERSION}, found {version}. Review an upgrade first.")
    DESTINATION.mkdir(parents=True, exist_ok=True)
    fonts = DESTINATION / "fonts"
    fonts.mkdir(exist_ok=True)
    for name in ("katex.min.js", "contrib/auto-render.min.js"):
        shutil.copyfile(SOURCE / "dist" / name, DESTINATION / Path(name).name)
    shutil.copyfile(SOURCE / "LICENSE", DESTINATION / "LICENSE")
    (DESTINATION / "VERSION").write_text(f"{VERSION}\n")
    # Modern browsers support WOFF2; omit duplicate WOFF/TTF fallback payloads.
    css = (SOURCE / "dist" / "katex.min.css").read_text()
    css = re.sub(
        r'src:(url\(fonts/[^)]+\.woff2\) format\("woff2"\))[^;}]*',
        r"src:\1",
        css,
    )
    for filename in re.findall(r"url\(fonts/([^)]+)\)", css):
        if not filename.endswith(".woff2"):
            raise SystemExit(f"Unexpected font format: {filename}")
        shutil.copyfile(SOURCE / "dist" / "fonts" / filename, fonts / filename)
    (DESTINATION / "katex.min.css").write_text(css)
    print(f"Vendored KaTeX {version} with local WOFF2 fonts.")


if __name__ == "__main__":
    main()
