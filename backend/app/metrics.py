"""Record how long generation takes and how many tokens it uses."""

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager

from langchain_core.callbacks import get_usage_metadata_callback

from . import budget, storage

# "guide", "teacher_turn", "visual", "quiz", or a plug-in tool's name (app/tools).
Kind = str


@contextmanager
def record(session_id: str, kind: Kind, mock: bool = False) -> Iterator[None]:
    """Save one generation record, whether the work succeeds or fails.

    A teacher turn's tokens include any visual or quiz made during that turn.
    """
    started = time.monotonic()
    succeeded = False
    # Context follows LangChain/LangGraph worker calls. Nested records keep the
    # same session; only the guarded transport writes dollars to the ledger.
    with budget.for_session(session_id), get_usage_metadata_callback() as usage:
        try:
            yield
            succeeded = True
        finally:
            totals = list(usage.usage_metadata.values())
            used = ", ".join(usage.usage_metadata) or os.getenv("OPENROUTER_MODEL", "")
            storage.add_generation(
                session_id,
                kind,
                model="mock" if mock else used,
                seconds=round(time.monotonic() - started, 2),
                succeeded=succeeded,
                input_tokens=sum(t["input_tokens"] for t in totals) if totals else None,
                output_tokens=sum(t["output_tokens"] for t in totals) if totals else None,
            )
