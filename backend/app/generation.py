"""Fixed workflow for the base guide: one model call, validation, one repair."""

import logging
import random
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from . import budget, models, visuals
from .schemas import (
    ArgumentEdge,
    ArgumentNode,
    GlossaryTerm,
    Guide,
    Limitation,
    Paper,
    Quiz,
    QuizDraft,
    QuizQuestion,
    QuizQuestionDraft,
    SummaryPoint,
    Visual,
    VisualDraft,
)

logger = logging.getLogger(__name__)
PROMPTS_DIR = Path(__file__).parent / "prompts"
Output = TypeVar("Output", bound=BaseModel)


class GenerationError(Exception):
    """Generation failed. The message is written for the learner."""


def check_output(
    schema: type[Output], payload: dict, paper: Paper
) -> tuple[Output | None, str | None]:
    """Return usable output, or a description the model can use to repair it."""
    try:
        output = schema.model_validate(payload)
    except ValidationError as exc:
        details = [
            f"{'.'.join(str(part) for part in error['loc']) or 'output'}: {error['msg']}"
            for error in exc.errors()
        ]
        return None, "\n".join(details)

    drop_unknown_sources(output, {passage.id for passage in paper.passages})
    return output, None


def drop_unknown_sources(value: object, known_ids: set[str]) -> None:
    """Remove citations that would be broken links. They're never worth a repair."""
    if isinstance(value, list):
        for item in value:
            drop_unknown_sources(item, known_ids)
    elif isinstance(value, BaseModel):
        if hasattr(value, "source_ids"):
            value.source_ids = [i for i in value.source_ids if i in known_ids]
        for name in type(value).model_fields:
            drop_unknown_sources(getattr(value, name), known_ids)


def generate(
    schema: type[Output],
    prompt_file: str,
    request: str,
    paper: Paper,
    background: str,
    extra_check: Callable[[Output], str | None] = lambda _: None,
    model_name: str | None = None,
) -> Output:
    """One specialist model call, validation, and at most one repair."""

    def review(payload: dict) -> tuple[Output | None, str | None]:
        output, problems = check_output(schema, payload, paper)
        problems = problems or extra_check(output)
        return (None, problems) if problems else (output, None)

    passages = "\n\n".join(f"[{p.id}] (page {p.page}) {p.text}" for p in paper.passages)
    reader = background.strip() or "Not provided."
    messages = [
        SystemMessage((PROMPTS_DIR / prompt_file).read_text()),
        HumanMessage(
            f"{request}Reader's background: {reader}\n\nPaper passages:\n\n{passages}"
        ),
    ]

    payload = models.structured_call(schema, messages, model_name)
    output, problems = review(payload)
    if output:
        return output

    logger.warning("%s failed validation; repairing once: %s", schema.__name__, problems)
    messages += [
        AIMessage(f"Previous output: {payload}"),
        HumanMessage(f"That output is invalid. Fix these problems:\n{problems}"),
    ]
    output, problems = review(models.structured_call(schema, messages, model_name))
    if output:
        return output

    logger.error("%s repair failed: %s", schema.__name__, problems)
    raise GenerationError(
        "The model did not produce valid output, even after one repair attempt. "
        "Retry, or try a different OPENROUTER_MODEL."
    )


def generate_guide(paper: Paper, background: str, mock: bool) -> Guide:
    if mock:
        return mock_guide(paper)
    return generate(Guide, "guide.md", "", paper, background)


def generate_visual(
    paper: Paper, background: str, concept: str, previous_html: str = ""
) -> Visual:
    request = f"What to show: {concept}\n\n"
    if previous_html:
        request += f"Revise this existing visual:\n{previous_html}\n\n"
    draft = generate(
        VisualDraft,
        "visualization.md",
        request,
        paper,
        background,
        extra_check=lambda visual: visuals.check_render(visual.html),
        model_name=models.visual_model_name(),
    )
    return Visual(**draft.model_dump(), id=f"v{uuid4().hex}")


def generate_quiz(paper: Paper, background: str, objective: str) -> Quiz:
    draft = generate(
        QuizDraft,
        "quiz.md",
        f"Learning objective: {objective}\n\n",
        paper,
        background,
        model_name=models.quiz_model_name(),
    )
    return build_quiz(draft)


def build_quiz(draft: QuizDraft) -> Quiz:
    """Give questions IDs and shuffle options, since models favor some positions."""
    questions = []
    for number, question in enumerate(draft.questions, start=1):
        correct_text = question.options[question.correct_option]
        options = random.sample(question.options, len(question.options))
        questions.append(
            QuizQuestion(
                **{
                    **question.model_dump(),
                    "options": options,
                    "correct_option": options.index(correct_text),
                },
                id=f"q{number}",
            )
        )
    return Quiz(id=f"z{uuid4().hex}", title=draft.title, questions=questions)


def describe_failure(exc: Exception) -> str:
    """Turn an exception into a safe, actionable message for the learner."""
    if isinstance(exc, (GenerationError, budget.BudgetError)):
        return str(exc)
    status = getattr(exc, "status_code", None)
    messages = {
        400: "OpenRouter rejected the request. Check that OPENROUTER_MODEL supports "
        "structured outputs and tool calling.",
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


def mock_visual() -> Visual:
    """Fake visual for development. It still runs as code in the sandbox."""
    return Visual(
        id=f"v{uuid4().hex}",
        title="[MOCK] Slider demo",
        caption="[MOCK] Placeholder caption; no model read this paper.",
        html="""
<h2>[MOCK] Slider demo</h2>
<label>Value <input id="mock-slider" type="range" min="0" max="10" value="3"></label>
<p>Current value: <output id="mock-output">3</output></p>
<script>
  const slider = document.getElementById("mock-slider");
  slider.addEventListener("input", () => {
    document.getElementById("mock-output").textContent = slider.value;
  });
</script>
""",
    )


def mock_quiz() -> Quiz:
    """Fake quiz for development. The correct option always reads 'Right'."""
    return build_quiz(
        QuizDraft(
            title="[MOCK] Practice quiz",
            questions=[
                QuizQuestionDraft(
                    prompt=f"[MOCK] Question {number}?",
                    options=["Right", "Wrong A", "Wrong B", "Wrong C"],
                    correct_option=0,
                    explanation="[MOCK] Placeholder explanation.",
                )
                for number in range(1, 4)
            ],
        )
    )
