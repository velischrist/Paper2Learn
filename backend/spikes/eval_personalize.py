"""Check how personalizing picks tools for a range of readers. Not part of the app.

Runs the app's own personalizing call (app/personalize.py) once per background below,
on one paper, and checks each pick against what a sensible teacher would expect:
tools it must include, tools it must leave out, and the 2-5 count. A miss isn't always
wrong, since the model weighs the paper too, but several misses mean the prompt needs work.

Run from the backend folder, with the same .env as the app:
    uv run python spikes/eval_personalize.py
    uv run python spikes/eval_personalize.py --pdf ~/Downloads/some-paper.pdf

It makes one small call per background (about 15), all counted by the app's budget
guard, and never prints the API key.
"""

import argparse
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

from app import budget, models, personalize  # noqa: E402
from app.ingestion import extract_passages  # noqa: E402
from app.schemas import Paper  # noqa: E402


@dataclass
class Case:
    background: str
    include: list[str] = field(default_factory=list)  # Each must be picked.
    any_of: list[str] = field(default_factory=list)  # At least one must be picked.
    exclude: list[str] = field(default_factory=list)  # None may be picked.
    theme: str | None = None  # Reported, not required.


CASES = [
    Case("Computer science undergraduate", include=["equation"]),
    Case("Artist and painter; I haven't done math since school", include=["picture"], exclude=["equation"]),
    Case("High-school student", include=["primer"]),
    Case("PhD student working in this paper's field", include=["equation"], exclude=["primer"]),
    Case("Biologist who is new to machine learning", include=["primer"]),
    Case("I'm a visual learner", include=["visual"]),
    Case("I like games and puzzles", include=["linkup"]),
    Case("Preparing for an exam, please test me a lot", include=["quiz"]),
    Case("Product manager who wants the big picture", include=["picture"], exclude=["equation"]),
    Case("Physics professor", include=["equation"], exclude=["primer"]),
    Case("Musician with no science background", any_of=["picture", "primer"], exclude=["equation"]),
    Case("Data scientist who learns by doing", any_of=["quiz", "linkup", "visual"]),
    Case("Retired history teacher", include=["primer"], exclude=["equation"]),
    Case("Not a math person, but I love diagrams", include=["visual"], exclude=["equation"]),
    Case("Ecologist studying forests", theme="green"),
]


def load_paper(path: Path) -> Paper:
    page_count, passages = extract_passages(path.read_bytes())
    return Paper(id="eval", filename=path.name, file_path=str(path), page_count=page_count, passages=passages)


def default_pdf() -> Path | None:
    uploads = sorted((BACKEND / "data" / "uploads").glob("*.pdf"), key=lambda p: p.stat().st_mtime)
    return uploads[-1] if uploads else None


def problems(case: Case, tools: list[str]) -> list[str]:
    found = []
    if not 2 <= len(tools) <= 5:
        found.append(f"{len(tools)} tools")
    found += [f"missing {tool}" for tool in case.include if tool not in tools]
    if case.any_of and not set(case.any_of) & set(tools):
        found.append(f"none of {'/'.join(case.any_of)}")
    found += [f"has {tool}" for tool in case.exclude if tool in tools]
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--pdf", type=Path, default=default_pdf(), help="The paper to judge fit against.")
    args = parser.parse_args()
    if error := models.config_error():
        sys.exit(error)
    if args.pdf is None:
        sys.exit("No paper given and none uploaded yet. Pass --pdf path/to/paper.pdf.")
    paper = load_paper(args.pdf.expanduser())
    print(f"Paper: {args.pdf.name} ({paper.page_count} pages). Model: {os.environ['OPENROUTER_MODEL']}\n")

    misses = 0
    for case in CASES:
        started = time.monotonic()
        try:
            result = personalize.ask(case.background, paper)
        except budget.BudgetError as exc:
            sys.exit(f"Stopped by the budget guard: {exc}")
        except Exception as exc:  # Report and carry on: the app would fall back here.
            print(f"ERROR  {case.background}\n       {exc!r}\n")
            misses += 1
            continue
        preferences = personalize.from_result(result, case.background)
        scores = " ".join(f"{fit.tool}={fit.score}" for fit in sorted(result.fits, key=lambda f: -f.score))
        found = problems(case, preferences.tools)
        if case.theme and preferences.theme != case.theme:
            found.append(f"color {preferences.theme}, expected {case.theme} (not required)")
        failed = [problem for problem in found if "not required" not in problem]
        misses += bool(failed)
        print(f"{'MISS ' if failed else 'ok   '} {case.background}")
        print(f"       picked {', '.join(preferences.tools)} · color {preferences.theme} · {time.monotonic() - started:.1f}s")
        print(f"       scores {scores}")
        for tool in preferences.tools:
            print(f"         {tool}: {preferences.reasons[tool]}")
        if found:
            print(f"       ! {'; '.join(found)}")
        print()

    print(f"{len(CASES) - misses}/{len(CASES)} as expected.")


if __name__ == "__main__":
    main()
