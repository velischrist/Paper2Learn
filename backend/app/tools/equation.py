"""Equation breakdowns: one equation from the paper, explored part by part.

The specialist returns the equation as LaTeX with each meaningful part wrapped in
\\htmlData{part=ID}{...}, plus a plain explanation of every part. The frontend renders
it with KaTeX and shows a part's explanation when the learner hovers, taps or focuses
it (frontend/src/tools/equation/). Nothing here is secret, so the browser gets it all.
"""

import re
from typing import Any
from uuid import uuid4

from langchain.tools import ToolRuntime, tool
from pydantic import BaseModel, Field, model_validator

from .. import generation, metrics, models, storage
from ..schemas import Paper
from .base import ToolKind

NAME = "equation"
PROMPT_FILE = "equation.md"
PART_MARKER = re.compile(r"\\htmlData\{part=([^}]*)\}")
PART_ID = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
# The browser trusts only \htmlData{part=...}. Refuse anything else that makes HTML.
FORBIDDEN = re.compile(r"\\(href|url|includegraphics|htmlClass|htmlId|htmlStyle)(?![a-zA-Z])")

TEACHER_RULE = (
    "For an equation, call `create_equation_explainer`. First check with "
    "`read_paper_sections` that the equation is in the paper, then name it (its number "
    "or page) and say what this learner finds hard. For a general request, choose the "
    "paper's most central equation. If the paper has no equations, say so and explain "
    "in words. Once it is made, point the learner to the breakdown and add at most one "
    "insight; don't repeat its equation or parts in the chat."
)


class EquationPart(BaseModel):
    id: str = Field(description="Short lower-case ID used in its marker, such as 'idf'.")
    name: str = Field(max_length=60, description="A few words, such as 'Inverse document frequency'. Symbols as inline LaTeX.")
    meaning: str = Field(description="One or two plain sentences on what this part does.")
    effect: str = Field(
        default="",
        description="How changing this part moves the result on the other side of the equation; empty if that doesn't apply.",
    )


class EquationDraft(BaseModel):
    """The schema requested from the model."""

    title: str
    caption: str = Field(description="One sentence on what to notice.")
    latex: str = Field(
        min_length=1,
        description="Display math without $ delimiters. Each part is wrapped as \\htmlData{part=ID}{...}.",
    )
    parts: list[EquationPart] = Field(min_length=2, max_length=12)
    source_ids: list[str] = Field(
        default_factory=list, description="The passage IDs where the equation appears."
    )

    @model_validator(mode="after")
    def every_part_is_marked_once(self) -> "EquationDraft":
        ids = [part.id for part in self.parts]
        if bad := [part_id for part_id in ids if not PART_ID.match(part_id)]:
            raise ValueError(
                f"Part IDs must start with a lower-case letter and use only a-z, 0-9 and _: {bad}."
            )
        if len(set(ids)) != len(ids):
            raise ValueError("Part IDs must be unique.")
        marked = PART_MARKER.findall(self.latex)
        if len(set(marked)) != len(marked):
            raise ValueError("Mark each part only once in latex.")
        if missing := sorted(set(ids) - set(marked)):
            raise ValueError(f"Parts with no \\htmlData{{part=...}} marker in latex: {missing}.")
        if extra := sorted(set(marked) - set(ids)):
            raise ValueError(f"Markers in latex with no matching part: {extra}.")
        if self.latex.count("{") != self.latex.count("}"):
            raise ValueError("latex has unbalanced braces.")
        if "$" in self.latex:
            raise ValueError("Write latex without $ delimiters.")
        if FORBIDDEN.search(self.latex):
            raise ValueError("Use only \\htmlData{part=...} markers: no links or other HTML commands.")
        return self


class Equation(EquationDraft):
    id: str
    message_id: int | None = None


def cites_its_passage(draft: EquationDraft) -> str | None:
    if draft.source_ids:
        return None
    return "Put the ID of the passage where the equation appears in source_ids."


def generate_equation(paper: Paper, background: str, request: str) -> Equation:
    draft = generation.generate(
        EquationDraft,
        PROMPT_FILE,
        f"Which equation, and what to focus on: {request}\n\n",
        paper,
        background,
        extra_check=cites_its_passage,
        model_name=models.visual_model_name(),  # Same setting as visuals: no new one.
    )
    return Equation(**draft.model_dump(), id=f"e{uuid4().hex}")


# runtime.context is a teacher.TeacherContext, typed Any to avoid a circular import.
@tool
def create_equation_explainer(runtime: ToolRuntime[Any], equation: str) -> str:
    """Have a specialist turn one equation from the paper into a breakdown the learner
    explores by hovering or tapping each part. It opens in the learning panel.

    Args:
        equation: Which equation (its name, number or page, such as "BM25 score, page 3")
            and what this learner finds hard. Only for an equation that is in the paper.
    """
    context = runtime.context
    try:
        with metrics.record(context.session.id, NAME):
            result = generate_equation(context.paper, context.session.background, equation)
    except generation.GenerationError as exc:
        return f"The equation breakdown could not be created. {exc}"
    storage.save_artifact(context.session.id, result)
    names = ", ".join(part.name for part in result.parts)
    return f"Saved equation breakdown {result.id}, titled '{result.title}'. Its parts: {names}."


def plain_latex(latex: str) -> str:
    """The equation without its markers, for the teacher."""
    return PART_MARKER.sub("", latex)


def describe(data: dict) -> dict:
    """What the teacher gets when the learner selects a breakdown and asks about it."""
    return {
        "caption": data["caption"],
        "equation": plain_latex(data["latex"]),
        "parts": [{"name": part["name"], "meaning": part["meaning"]} for part in data["parts"]],
    }


def mock_equation(session_id: str = "") -> Equation:
    """Fake breakdown for development. It still renders and can be hovered."""
    placeholder = "[MOCK] Placeholder; no model read this paper."
    return Equation(
        id=f"e{uuid4().hex}",
        title="[MOCK] Equation breakdown",
        caption="[MOCK] Placeholder caption; no model read this paper.",
        latex=(
            r"\htmlData{part=output}{y} = \htmlData{part=slope}{m}\,"
            r"\htmlData{part=input}{x} + \htmlData{part=intercept}{b}"
        ),
        parts=[
            EquationPart(id="output", name="[MOCK] Output", meaning=placeholder),
            EquationPart(id="slope", name="[MOCK] Slope $m$", meaning=placeholder,
                         effect="[MOCK] A larger slope makes $y$ rise faster as $x$ grows."),
            EquationPart(id="input", name="[MOCK] Input", meaning=placeholder),
            EquationPart(id="intercept", name="[MOCK] Intercept", meaning=placeholder),
        ],
    )


KIND = ToolKind(
    name=NAME,
    model=Equation,
    tool=create_equation_explainer,
    teacher_rule=TEACHER_RULE,
    mock=mock_equation,
    mock_word="equation",
    describe=describe,
)
