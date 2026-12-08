"""Linkup: a grouping puzzle built from the paper.

A board of 12 tiles on one topic: the whole paper, or one section of it. Nine form 3
groups of 3, each group tied to one concept in the paper. The other three are
outsiders: terms the paper never mentions, each tempting because it resembles one of
the groups. The learner knows the outsiders form a fourth group, "Not in this paper",
and finds all four groups three tiles at a time, with four mistakes to spare.

The specialist only writes the puzzle; the game itself is ordinary code in the
frontend (frontend/src/tools/linkup/). Code checks keep the puzzle honest: every group
term is quoted from the paper, no outsider appears in it, and everything cites a
passage. A second call then solves the board without the answer key, to catch puzzles
with more than one reading.
"""

import logging
import re
import unicodedata
from typing import Any
from uuid import uuid4

from langchain.tools import ToolRuntime, tool
from pydantic import BaseModel, Field, model_validator

from .. import budget, generation, metrics, models, storage
from ..schemas import Paper
from .base import ToolKind

logger = logging.getLogger(__name__)

NAME = "linkup"
PROMPT_FILE = "linkup.md"
SOLVER_PROMPT_FILE = "linkup_solver.md"
TILE_CHARS = 28
TILE_WORDS = 3
MISTAKES = 4  # Set by code, not the model.

TEACHER_RULE = (
    "When the learner asks for a game, a word puzzle or Linkup, call `create_linkup`. "
    "Give its topic: the whole paper, unless the learner names a section or idea. Say "
    "what this learner finds hard. Once it is made, hand off in about 60 words at most: "
    "one sentence naming the puzzle, and how to start (find three groups of three that "
    "share a concept from the paper, and the three outsiders the paper never mentions). "
    "Never name its groups, its terms or its outsiders: that would give the answers away."
)


def norm(text: str) -> str:
    """Compare terms the way a reader would: case, spacing, hyphens and ligatures aside.

    PDF extraction splits "self-supervised" across lines and turns "fi" into one
    character, so both sides are normalized the same way.
    """
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"[\s\-‐-―_]+", " ", text).strip()


class LinkGroup(BaseModel):
    concept: str = Field(max_length=40, description="The concept the three terms share, shown once solved.")
    terms: list[str] = Field(min_length=3, max_length=3, description="Three terms quoted word for word from the paper.")
    level: int = Field(ge=1, le=3, description="1 is the easiest group, 3 the hardest; each used once.")
    explanation: str = Field(description="One or two sentences on how the three relate to the concept in this paper.")
    source_ids: list[str] = Field(default_factory=list, description="The passages that show it.")


class Outsider(BaseModel):
    term: str = Field(description="A term the paper never mentions, from outside the topic.")
    resembles: str = Field(description="The concept of the group it could be mistaken for.")
    why_not: str = Field(description="One sentence on why it isn't part of this paper.")
    source_ids: list[str] = Field(
        default_factory=list, description="The passages that show what the paper does instead."
    )


class LinkupDraft(BaseModel):
    """The schema requested from the specialist."""

    title: str
    topic: str = Field(
        max_length=80,
        description="What the puzzle covers: 'The whole paper', or a section or idea, such as 'How TESSERA is trained'.",
    )
    groups: list[LinkGroup] = Field(min_length=3, max_length=3)
    outsiders: list[Outsider] = Field(min_length=3, max_length=3)

    @model_validator(mode="after")
    def makes_a_fair_board(self) -> "LinkupDraft":
        if sorted(group.level for group in self.groups) != [1, 2, 3]:
            raise ValueError("Give the three groups the levels 1, 2 and 3, one each.")
        concepts = [norm(group.concept) for group in self.groups]
        if len(set(concepts)) != len(concepts):
            raise ValueError("Give each group its own concept.")
        seen: set[str] = set()
        for tile in self.tiles():
            if not tile.strip():
                raise ValueError("Every tile needs a term.")
            if len(tile) > TILE_CHARS or len(tile.split()) > TILE_WORDS:
                raise ValueError(
                    f"'{tile}' is too long for a tile; use at most {TILE_WORDS} words "
                    f"and {TILE_CHARS} characters."
                )
            if norm(tile) in seen:
                raise ValueError(f"'{tile}' appears twice; all 12 tiles must differ.")
            seen.add(norm(tile))
        return self

    def tiles(self) -> list[str]:
        return [term for group in self.groups for term in group.terms] + [o.term for o in self.outsiders]


class Linkup(LinkupDraft):
    id: str
    mistakes_allowed: int = MISTAKES
    message_id: int | None = None


class SolverAnswer(BaseModel):
    """What the solver returns: its own reading of the board, with no answer key."""

    groups: list[list[str]] = Field(min_length=3, max_length=3, description="The three groups of three from the paper.")
    outsiders: list[str] = Field(min_length=3, max_length=3, description="The three terms not in the paper.")


# ---- Coded checks ---------------------------------------------------------------------


def paper_problems(draft: LinkupDraft, paper: Paper) -> str | None:
    """Checks that need the paper's text. Run after unknown passage IDs are dropped."""
    text = norm(" ".join(passage.text for passage in paper.passages))
    problems = []
    for group in draft.groups:
        if missing := [term for term in group.terms if norm(term) not in text]:
            problems.append(
                f"Group '{group.concept}': {missing} not found in the paper. Quote terms word for word."
            )
        if not group.source_ids:
            problems.append(f"Group '{group.concept}': cite at least one passage in source_ids.")
    if found := [o.term for o in draft.outsiders if norm(o.term) in text]:
        problems.append(
            f"Outsiders {found} appear in the paper. Choose terms the paper never mentions."
        )
    if uncited := [o.term for o in draft.outsiders if not o.source_ids]:
        problems.append(f"Cite at least one passage for each outsider. Missing: {uncited}.")
    return "\n".join(problems) or None


def solver_problems(answer: SolverAnswer, tiles: list[str]) -> str | None:
    """The solver must use each tile exactly once."""
    if any(len(group) != 3 for group in answer.groups):
        return "Give exactly three groups of three tiles."
    used = [norm(tile) for group in answer.groups for tile in group] + [norm(t) for t in answer.outsiders]
    if sorted(used) != sorted(norm(tile) for tile in tiles):
        return "Use each of the 12 tiles exactly once, spelled as given."
    return None


def disagreement(puzzle: LinkupDraft, answer: SolverAnswer) -> str | None:
    """How the solver's reading differs from the key, as feedback for the specialist."""
    key = {frozenset(norm(term) for term in group.terms) for group in puzzle.groups}
    problems = [
        f"A solver who hadn't seen the answers grouped {', '.join(group)} together."
        for group in answer.groups
        if frozenset(norm(t) for t in group) not in key
    ]
    outsiders = {norm(o.term) for o in puzzle.outsiders}
    if {norm(t) for t in answer.outsiders} != outsiders:
        problems.append(f"The solver picked {', '.join(answer.outsiders)} as the terms not in the paper.")
    if not problems:
        return None
    return (
        "\n".join(problems)
        + "\nMake each group's concept clearer, so that only the intended reading works."
    )


# ---- Generation -----------------------------------------------------------------------


def write_puzzle(paper: Paper, background: str, request: str, feedback: str = "") -> LinkupDraft:
    if feedback:
        request += f"A previous puzzle on this was ambiguous:\n{feedback}\n\n"
    return generation.generate(
        LinkupDraft,
        PROMPT_FILE,
        request,
        paper,
        background,
        extra_check=lambda draft: paper_problems(draft, paper),
        model_name=models.visual_model_name(),  # Same setting as visuals: no new one.
    )


def solve(puzzle: LinkupDraft, paper: Paper) -> SolverAnswer | None:
    """The solver's reading of the board, or None if it couldn't give one.

    Advisory: a solver that fails is logged and skipped, not allowed to block a puzzle
    that already passed every code check. Budget stops still propagate.
    """
    tiles = sorted(puzzle.tiles(), key=norm)  # Not in the key's order.
    request = "Tiles:\n" + "\n".join(f"- {tile}" for tile in tiles) + "\n\n"
    try:
        return generation.generate(
            SolverAnswer,
            SOLVER_PROMPT_FILE,
            request,
            paper,
            "",
            extra_check=lambda answer: solver_problems(answer, tiles),
            model_name=models.visual_model_name(),
        )
    except budget.BudgetError:
        raise
    except Exception as exc:  # The solver is a check, not a requirement.
        logger.warning("Linkup solver check skipped: %r", exc)
        return None


def generate_linkup(paper: Paper, background: str, topic: str) -> Linkup:
    request = f"The puzzle's topic, and what this learner finds hard: {topic}\n\n"
    puzzle = write_puzzle(paper, background, request)
    answer = solve(puzzle, paper)
    feedback = disagreement(puzzle, answer) if answer else None
    if feedback:
        logger.warning("Linkup puzzle was ambiguous; writing it once more: %s", feedback)
        try:
            retry = write_puzzle(paper, background, request, feedback)
        except generation.GenerationError:
            retry = None  # Keep the first puzzle: it passed every code check.
        if retry is not None:
            puzzle = retry
            answer = solve(puzzle, paper)
            if answer and (still := disagreement(puzzle, answer)):
                logger.warning("Linkup kept a puzzle the solver still read differently: %s", still)
    return Linkup(**puzzle.model_dump(), id=f"lu{uuid4().hex}")


# runtime.context is a teacher.TeacherContext, typed Any to avoid a circular import.
@tool
def create_linkup(runtime: ToolRuntime[Any], topic: str) -> str:
    """Have a specialist build a Linkup puzzle from the paper on one topic: 12 tiles that
    form 3 groups of 3, each tied to one concept in the paper, plus 3 outsiders the paper
    never mentions. The learner plays it in the learning panel.

    Args:
        topic: The whole paper, or a section or idea (such as "how TESSERA is trained"),
            and what this learner finds hard.
    """
    context = runtime.context
    try:
        with metrics.record(context.session.id, NAME):
            result = generate_linkup(context.paper, context.session.background, topic)
    except generation.GenerationError as exc:
        return f"The Linkup puzzle could not be created. {exc}"
    storage.save_artifact(context.session.id, result)
    concepts = "; ".join(group.concept for group in sorted(result.groups, key=lambda g: g.level))
    return (
        f"Saved Linkup puzzle {result.id}, titled '{result.title}', on {result.topic}. Its "
        f"concepts, for you only: {concepts}. Don't reveal them, its terms or its outsiders."
    )


def describe(data: dict) -> dict:
    """What the teacher gets when the learner selects the puzzle and asks about it."""
    return {
        "topic": data["topic"],
        "groups": [
            {"concept": group["concept"], "terms": group["terms"], "explanation": group["explanation"]}
            for group in sorted(data["groups"], key=lambda g: g["level"])
        ],
        "outsiders": [{"term": o["term"], "why_not": o["why_not"]} for o in data["outsiders"]],
        "note": "The learner may still be playing: give hints before answers.",
    }


def mock_linkup(session_id: str = "") -> Linkup:
    """Fake puzzle for development. Its groups are fixed, so the game can be tested."""

    def group(concept: str, terms: list[str], level: int) -> LinkGroup:
        return LinkGroup(concept=f"[MOCK] {concept}", terms=terms, level=level,
                         explanation="[MOCK] Placeholder; no model read this paper.")

    def outsider(term: str, resembles: str) -> Outsider:
        return Outsider(term=term, resembles=f"[MOCK] {resembles}",
                        why_not="[MOCK] It isn't in this paper.")

    return Linkup(
        id=f"lu{uuid4().hex}",
        title="[MOCK] Linkup",
        topic="[MOCK] The whole paper",
        groups=[
            group("Fruit", ["Apple", "Pear", "Plum"], 1),
            group("Colors", ["Red", "Blue", "Green"], 2),
            group("Animals", ["Cat", "Dog", "Cow"], 3),
        ],
        outsiders=[outsider("Tuesday", "Fruit"), outsider("Piano", "Colors"), outsider("Cloud", "Animals")],
    )


KIND = ToolKind(
    name=NAME,
    model=Linkup,
    tool=create_linkup,
    teacher_rule=TEACHER_RULE,
    mock=mock_linkup,
    mock_word="linkup",
    describe=describe,
)
