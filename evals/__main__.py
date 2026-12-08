"""Prepare papers and export Harbor tasks. Run experiments with Harbor itself."""

import argparse
from pathlib import Path
from unittest.mock import patch

from app import ingestion
from app.schemas import Paper

from .common import write
from .tasks import export


def prepare(pdf: Path, destination: Path, paper_id: str, max_pages: int = ingestion.MAX_PAGES):
    if destination.exists():
        raise ValueError("Preparation output already exists; choose a new directory.")
    if max_pages < 1:
        raise ValueError("max_pages must be positive.")
    # Offline eval preparation may include long appendices. The application's
    # upload limit remains unchanged outside this bounded extraction call.
    with patch.object(ingestion, "MAX_PAGES", max_pages):
        pages, passages = ingestion.extract_passages(pdf.read_bytes())
    paper = Paper(id=paper_id, filename=pdf.name, file_path=str(pdf.resolve()), page_count=pages, passages=passages)
    write(destination / "paper.json", paper.model_dump())
    write(destination / "cases.json", {"fixture": False, "cases": [
        {"id": f"{paper_id}-{i}", "paper": "paper.json",
         "background": "An undergraduate reader unfamiliar with this paper.",
         "objective": objective}
        for i, objective in enumerate((
            "Explain the paper's main mechanism and why it addresses the stated problem.",
            "Explain the evidence supporting the paper's main claim and a stated limitation.",
        ), start=1)
    ]})
    print(f"Prepared {destination}: two runnable cases, grounded in the extracted paper passages.")



def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("prepare", help="Extract a PDF into two runnable cases; no model calls.")
    p.add_argument("pdf", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--paper-id", required=True)
    p.add_argument("--max-pages", type=int, default=ingestion.MAX_PAGES,
                   help="Offline extraction limit; does not change the app's upload limit.")
    p = commands.add_parser("export", help="Export Harbor tasks and two-agent job configs; no model calls.")
    p.add_argument("--dataset", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--task", choices=("quiz", "visual", "both"), default="both")
    p.add_argument("--demo", action="store_true")
    p.add_argument("--quiz-model")
    p.add_argument("--visual-model")
    p.add_argument("--judge-model")
    p = commands.add_parser("oracle", help="Export two free Harbor oracle jobs using fixed reference artifacts.")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--task", choices=("quiz", "visual", "both"), default="both")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args.pdf, args.out, args.paper_id, args.max_pages)
        elif args.command == "oracle":
            from .oracle import DATASET
            export(DATASET, args.out, demo=True, task=args.task, oracle=True)
        else:
            export(args.dataset, args.out, args.demo, args.task,
                   args.quiz_model, args.visual_model, args.judge_model)
    except (ValueError, OSError, ingestion.PaperRejected) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
