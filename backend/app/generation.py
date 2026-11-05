"""Fixed workflow for the base guide: one model call, validation, one repair."""

import logging
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import ValidationError

from . import models
from .schemas import (
    ArgumentEdge,
    ArgumentNode,
    GlossaryTerm,
    Guide,
    Limitation,
    Paper,
    SummaryPoint,
)

logger = logging.getLogger(__name__)
PROMPTS_DIR = Path(__file__).parent / "prompts"


class GenerationError(Exception):
    """Generation failed. The message is written for the learner."""


def find_guide_problems(payload: dict, paper: Paper) -> tuple[Guide | None, str | None]:
    """Return a usable guide, or a description the model can use to repair it."""
    try:
        guide = Guide.model_validate(payload)
    except ValidationError as exc:
        details = [
            f"{'.'.join(str(part) for part in error['loc']) or 'guide'}: {error['msg']}"
            for error in exc.errors()
        ]
        return None, "\n".join(details)

    known_ids = {passage.id for passage in paper.passages}
    unknown_ids = sorted(guide.source_ids() - known_ids)
    if unknown_ids:
        return None, f"These source IDs are not in the paper: {', '.join(unknown_ids)}"
    return guide, None


def generate_guide(paper: Paper, background: str, mock: bool) -> Guide:
    if mock:
        return mock_guide(paper)

    passages = "\n\n".join(f"[{p.id}] (page {p.page}) {p.text}" for p in paper.passages)
    reader = background.strip() or "Not provided."
    messages = [
        SystemMessage((PROMPTS_DIR / "guide.md").read_text()),
        HumanMessage(f"Reader's background: {reader}\n\nPaper passages:\n\n{passages}"),
    ]

    payload = models.structured_call(Guide, messages)
    guide, problems = find_guide_problems(payload, paper)
    if guide:
        return guide

    logger.warning("Guide failed validation; repairing once: %s", problems)
    messages += [
        AIMessage(f"Previous output: {payload}"),
        HumanMessage(f"That guide is invalid. Fix these problems:\n{problems}"),
    ]
    guide, problems = find_guide_problems(models.structured_call(Guide, messages), paper)
    if guide:
        return guide

    logger.error("Guide repair failed: %s", problems)
    raise GenerationError(
        "The model did not produce a valid guide, even after one repair attempt. "
        "Retry, or try a different OPENROUTER_MODEL."
    )


def describe_failure(exc: Exception) -> str:
    """Turn an exception into a safe, actionable message for the learner."""
    if isinstance(exc, GenerationError):
        return str(exc)
    status = getattr(exc, "status_code", None)
    messages = {
        400: "OpenRouter rejected the request. Check that OPENROUTER_MODEL supports "
        "structured outputs.",
        401: "OpenRouter rejected the API key. Check OPENROUTER_API_KEY.",
        402: "The OpenRouter account has too few credits for this request.",
        404: "OpenRouter could not use this model. Check OPENROUTER_MODEL.",
        429: "OpenRouter is rate limiting requests. Wait a moment and retry.",
    }
    return messages.get(status, "The model request failed. Retry in a moment.")


def mock_guide(paper: Paper) -> Guide:
    """Fake guide for development. Its text is labelled and is not an explanation."""
    passages = paper.passages

    def cite(position: int) -> list[str]:
        return [passages[position * (len(passages) - 1) // 5].id]

    nodes = [
        ("n1", "Mock problem"),
        ("n2", "Mock proposed approach"),
        ("n3", "Mock first experiment"),
        ("n4", "Mock second experiment"),
        ("n5", "Mock conclusion"),
    ]
    edges = [
        ("n1", "n2", "motivates"),
        ("n2", "n3", "tested by"),
        ("n2", "n4", "tested by"),
        ("n3", "n5", "supports"),
        ("n4", "n5", "supports"),
        ("n1", "n5", "answered by"),
    ]
    return Guide(
        paper_title=f"[MOCK] {paper.filename}",
        summary=[
            SummaryPoint(
                text=f"[MOCK] Placeholder point {i + 1}; no model read this paper.",
                source_ids=cite(i),
            )
            for i in range(3)
        ],
        glossary=[
            GlossaryTerm(
                term=f"Mock term {i + 1}",
                definition="[MOCK] Placeholder definition.",
                origin="paper" if i % 2 else "background",
                source_ids=cite(i) if i % 2 else [],
            )
            for i in range(5)
        ],
        argument_nodes=[
            ArgumentNode(
                id=node_id,
                label=label,
                detail="[MOCK] Placeholder step.",
                source_ids=cite(i),
            )
            for i, (node_id, label) in enumerate(nodes)
        ],
        argument_edges=[
            ArgumentEdge(source=source, target=target, label=label)
            for source, target, label in edges
        ],
        learning_objectives=["[MOCK] Objective one.", "[MOCK] Objective two."],
        limitations=[Limitation(text="[MOCK] Placeholder limitation.", source_ids=cite(5))],
    )
