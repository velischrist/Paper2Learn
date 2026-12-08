"""Identify evaluator changes separately from agent changes."""

import hashlib

from . import BACKEND, ROOT

VERSION = "2"


def identity() -> dict:
    files = [ROOT / "evals" / name for name in (
        "checks.py", "render.py", "browser_measure.js", "judge.py", "worker.py", "protocol.py", "common.py", "harbor.py", "oracle.py",
        "rubrics/quiz.txt", "rubrics/visual.txt")]
    files += [BACKEND / "app" / name for name in ("visuals.py", "visual_math.py", "visual_check.py")]
    files += [p for p in (BACKEND / "app/vendor").rglob("*") if p.is_file()]
    files += [BACKEND / "uv.lock"]
    files += [p for p in (ROOT / "evals/oracle").glob("*") if p.suffix in {".json", ".html"}]
    sha = hashlib.sha256()
    for path in sorted(files):
        sha.update(str(path.relative_to(ROOT)).encode())
        sha.update(path.read_bytes())
    return {"version": VERSION, "sha256": sha.hexdigest()}
