"""Write pilot data to a JSON file.

Usage: uv run python export_data.py [output.json]

Exports quiz attempts, feedback, generation times, and token usage. Conversations,
learner backgrounds, and uploaded PDFs are left out. See the README.
"""

import json
import sys
from pathlib import Path

from app import storage


def main() -> None:
    storage.init(recover_interrupted=False)
    default = storage.data_dir() / "pilot-export.json"
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else default
    sessions = storage.export_sessions()
    output.write_text(json.dumps({"sessions": sessions}, indent=2))
    print(f"Wrote {len(sessions)} sessions to {output}")


if __name__ == "__main__":
    main()
