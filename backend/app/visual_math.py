"""Self-contained KaTeX assets for the opaque-origin visual frame."""

import base64
import re
from pathlib import Path

APP = Path(__file__).resolve().parent
VENDOR = APP / "vendor" / "katex"


def _font_url(match: re.Match[str]) -> str:
    encoded = base64.b64encode((VENDOR / "fonts" / match[1]).read_bytes()).decode("ascii")
    return f"url(data:font/woff2;base64,{encoded})"


STYLE = re.sub(
    r"url\(fonts/([^)]+)\)", _font_url, (VENDOR / "katex.min.css").read_text()
)
STYLE += """
:not(.katex-display) > .katex {
  display: inline-block;
  max-width: 100%;
  overflow-x: auto;
  overflow-y: hidden;
  padding: .12em 0;
  vertical-align: middle;
}
.katex-display {
  max-width: 100%;
  overflow-x: auto;
  overflow-y: hidden;
  padding: .2em 0;
}
.katex-display > .katex { width: max-content; min-width: 100%; }
.katex-error { color: #a3312b; overflow-wrap: anywhere; }
"""
SCRIPTS = "\n".join(
    (VENDOR / name).read_text() for name in ("katex.min.js", "auto-render.min.js")
)
RUNTIME = (APP / "visual_math.js").read_text()
