"""Run the real guide workflow on a PDF through OpenRouter. This spends credits.

Usage: uv run python live_smoke.py path/to/paper.pdf
"""

import sys
import time
from pathlib import Path

from app import generation, ingestion, models
from app.schemas import Paper


def main() -> None:
    if error := models.config_error():
        sys.exit(error)
    if models.mock_enabled():
        sys.exit("Turn off PAPER2LEARN_MOCK_LLM: this check needs the real model.")

    path = Path(sys.argv[1])
    page_count, passages = ingestion.extract_passages(path.read_bytes())
    paper = Paper(
        id="smoke",
        filename=path.name,
        file_path=str(path),
        page_count=page_count,
        passages=passages,
    )

    started = time.monotonic()
    guide = generation.generate_guide(paper, background="", mock=False)
    print(f"Valid guide in {time.monotonic() - started:.0f}s: {guide.paper_title}")
    print(guide.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
