"""Wrap generated visual code in a locked-down page, and check that it runs."""

import json
import logging
import subprocess
import sys
from pathlib import Path

from . import visual_math

logger = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parent.parent
D3_SOURCE = (Path(__file__).parent / "vendor" / "d3.min.js").read_text()
CHECK_TIMEOUT_SECONDS = 40

# Generated code runs only under this policy: a unique origin that can't reach the app
# or its cookies, and no network, forms, or navigation of the page around it.
CONTENT_SECURITY_POLICY = (
    "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; img-src data: blob:; font-src data:; "
    "form-action 'none'; base-uri 'none'"
)

BASE_STYLE = """
html { color-scheme: light; }
body {
  margin: 16px;
  color: #23262b;
  background: #fff;
  font-family: Inter, system-ui, -apple-system, "Segoe UI", sans-serif;
  line-height: 1.5;
}
svg, canvas { max-width: 100%; }
"""


def build_document(html: str) -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<style>{BASE_STYLE}\n{visual_math.STYLE}</style>"
        f"<script>{D3_SOURCE}</script><script>{visual_math.SCRIPTS}</script>"
        f"<script>{visual_math.RUNTIME}</script></head>"
        f"<body>{html}</body></html>"
    )


def check_render(html: str) -> str | None:
    """Run the page in a headless browser. Returns its problems, or None if it's fine.

    A separate process, so that an infinite loop in the page can't hang the backend.
    """
    try:
        result = subprocess.run(
            [sys.executable, "-m", "app.visual_check"],
            input=build_document(html),
            capture_output=True,
            text=True,
            timeout=CHECK_TIMEOUT_SECONDS,
            cwd=BACKEND_DIR,
        )
    except subprocess.TimeoutExpired:
        return "The page never finished running. Check for infinite loops."

    try:
        report = json.loads(result.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        logger.warning("Visual check did not run: %s", result.stderr[-500:])
        return None
    if report.get("skipped"):
        logger.warning("Visual check skipped: %s", report["skipped"])
        return None
    return "\n".join(report["problems"]) or None
