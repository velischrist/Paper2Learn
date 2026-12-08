"""Primers: a short textbook chapter on one concept the paper assumes you know.

The guide says what the paper does, and the glossary gives each term a sentence or
two. A Primer is the layer behind that: it teaches one background idea properly,
with a worked example and questions to check yourself, then ties it back to the
paper with page links. The general chapter is background knowledge, so the card
labels it that way; every claim about the paper itself must cite a passage.

The frontend is frontend/src/tools/primer/. Nothing here is secret, so the browser
gets it all.
"""

import re
from typing import Any
from uuid import uuid4

from langchain.tools import ToolRuntime, tool
from pydantic import BaseModel, Field, model_validator

from .. import generation, metrics, models, storage
from ..schemas import Paper
from .base import ToolKind

NAME = "primer"
PROMPT_FILE = "primer.md"
SECTION_WORDS = (40, 180)
TAKEAWAY_WORDS = 25
TOTAL_WORDS = 800
DOLLAR = re.compile(r"(?<!\\)\$")

TEACHER_RULE = (
    "When the learner asks what the paper assumes, asks for a primer, or asks to be taught "
    "a background concept (a method, idea or math tool the paper uses but doesn't teach), "
    "call `create_primer` instead of explaining in the chat. If they don't name a concept, "
    "choose the one this learner most likely lacks, judging from their background and the "
    "guide, and say which you chose. Name the concept and what this learner finds hard. "
    "Not for the paper's own content (use the guide and chat), and not for a one-line "
    "definition (answer in chat; the glossary has short ones). Once it is made, point the "
    "learner to it and don't repeat it in the chat."
)


def words(text: str) -> int:
    return len(text.split())


class PrimerSection(BaseModel):
    heading: str = Field(max_length=60)
    body: str = Field(description="40 to 180 words of Markdown. Inline math between $...$.")


class CheckQuestion(BaseModel):
    question: str
    answer: str = Field(description="The answer, and in a sentence why.")


class PaperLink(BaseModel):
    """A claim about the paper. Its field is named source_ids so that
    generation.drop_unknown_sources removes made-up passage IDs from it."""

    text: str = Field(description="One sentence about the paper.")
    source_ids: list[str] = Field(default_factory=list, description="The passages it comes from.")


class PrimerDraft(BaseModel):
    """The schema requested from the model."""

    title: str
    concept: str = Field(max_length=60, description="The concept taught, such as 'Barlow Twins'.")
    why_you_need_it: PaperLink = Field(description="One sentence: where the paper relies on this concept.")
    sections: list[PrimerSection] = Field(min_length=2, max_length=4)
    example_title: str = Field(max_length=80)
    example_steps: list[str] = Field(
        min_length=2, max_length=6, description="A tiny concrete case, one step each."
    )
    takeaways: list[str] = Field(min_length=3, max_length=3)
    in_this_paper: list[PaperLink] = Field(min_length=1, max_length=3)
    check: list[CheckQuestion] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def reads_like_a_short_chapter(self) -> "PrimerDraft":
        for index, section in enumerate(self.sections):
            count = words(section.body)
            if not SECTION_WORDS[0] <= count <= SECTION_WORDS[1]:
                raise ValueError(
                    f"Section {index + 1} ('{section.heading}') has {count} words; "
                    f"write {SECTION_WORDS[0]} to {SECTION_WORDS[1]}."
                )
        headings = [section.heading.strip().lower() for section in self.sections]
        if len(set(headings)) != len(headings):
            raise ValueError("Give each section its own heading.")
        if long := [t for t in self.takeaways if words(t) > TAKEAWAY_WORDS]:
            raise ValueError(f"Keep each takeaway to {TAKEAWAY_WORDS} words: {long[0][:60]}...")
        total = sum(words(text) for text in self.texts())
        if total > TOTAL_WORDS:
            raise ValueError(f"The primer has {total} words; keep it under {TOTAL_WORDS}.")
        if unbalanced := [text for text in self.texts() if len(DOLLAR.findall(text)) % 2]:
            raise ValueError(
                f"Unbalanced $ in: {unbalanced[0][:60]}... Wrap each inline formula in a pair of $."
            )
        return self

    def texts(self) -> list[str]:
        """Every piece of text the learner reads."""
        return [
            self.why_you_need_it.text,
            *(f"{s.heading} {s.body}" for s in self.sections),
            self.example_title,
            *self.example_steps,
            *self.takeaways,
            *(link.text for link in self.in_this_paper),
            *(f"{q.question} {q.answer}" for q in self.check),
        ]


class Primer(PrimerDraft):
    id: str
    message_id: int | None = None


def cites_the_paper(draft: PrimerDraft) -> str | None:
    """Claims about the paper must cite it. Runs after unknown IDs are dropped."""
    problems = []
    if not draft.why_you_need_it.source_ids:
        problems.append("Cite the passages where the paper relies on the concept in why_you_need_it.source_ids.")
    if uncited := [i + 1 for i, link in enumerate(draft.in_this_paper) if not link.source_ids]:
        problems.append(f"Cite at least one passage for each in_this_paper entry. Missing: {uncited}.")
    return "\n".join(problems) or None


def generate_primer(paper: Paper, background: str, request: str) -> Primer:
    draft = generation.generate(
        PrimerDraft,
        PROMPT_FILE,
        f"Which concept, and what this learner finds hard: {request}\n\n",
        paper,
        background,
        extra_check=cites_the_paper,
        model_name=models.visual_model_name(),  # Same setting as visuals: no new one.
    )
    return Primer(**draft.model_dump(), id=f"pr{uuid4().hex}")


# runtime.context is a teacher.TeacherContext, typed Any to avoid a circular import.
@tool
def create_primer(runtime: ToolRuntime[Any], concept: str) -> str:
    """Have a specialist write a short textbook chapter on one concept the paper assumes
    the learner knows, with a worked example and questions to check themselves. It opens
    in the learning panel.

    Args:
        concept: Which concept (such as "Barlow Twins" or "self-supervised learning") and
            what this learner finds hard about it.
    """
    context = runtime.context
    try:
        with metrics.record(context.session.id, NAME):
            result = generate_primer(context.paper, context.session.background, concept)
    except generation.GenerationError as exc:
        return f"The primer could not be created. {exc}"
    storage.save_artifact(context.session.id, result)
    headings = "; ".join(section.heading for section in result.sections)
    return f"Saved primer {result.id} on '{result.concept}'. Its sections: {headings}."


def describe(data: dict) -> dict:
    """What the teacher gets when the learner selects a primer and asks about it."""
    return {
        "concept": data["concept"],
        "takeaways": data["takeaways"],
        "in_this_paper": [link["text"] for link in data["in_this_paper"]],
    }


def mock_primer(session_id: str = "") -> Primer:
    """Fake primer for development. Every part is filled in, so the card can be tested."""
    filler = " ".join(["[MOCK] Placeholder text; no model read this paper."] * 6)
    return Primer(
        id=f"pr{uuid4().hex}",
        title="[MOCK] Primer",
        concept="[MOCK] A background concept",
        why_you_need_it=PaperLink(text="[MOCK] The paper relies on this concept."),
        sections=[
            PrimerSection(heading="[MOCK] The idea", body=filler),
            PrimerSection(heading="[MOCK] How it works", body=filler),
        ],
        example_title="[MOCK] A tiny example",
        example_steps=["[MOCK] First step, with $x = 1$.", "[MOCK] Second step."],
        takeaways=["[MOCK] First takeaway.", "[MOCK] Second takeaway.", "[MOCK] Third takeaway."],
        in_this_paper=[PaperLink(text="[MOCK] How the paper uses it.")],
        check=[
            CheckQuestion(question="[MOCK] First question?", answer="[MOCK] First answer."),
            CheckQuestion(question="[MOCK] Second question?", answer="[MOCK] Second answer."),
        ],
    )


KIND = ToolKind(
    name=NAME,
    model=Primer,
    tool=create_primer,
    teacher_rule=TEACHER_RULE,
    mock=mock_primer,
    mock_word="assumes",
    describe=describe,
)
