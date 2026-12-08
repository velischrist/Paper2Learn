"""Blinded, text-only judgments with validated scores and evidence references."""

import json
from pathlib import Path
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, StrictInt

from .adapter import one_call
from .common import Case, artifact_content

RUBRICS = Path(__file__).parent / "rubrics"
QUIZ_DIMENSIONS = ("correctness", "unambiguity", "learning_value", "distractor_quality")
VISUAL_DIMENSIONS = ("scientific_correctness", "objective_alignment", "explanatory_clarity")


class Evidence(BaseModel):
    passage_id: str
    quote: str = Field(min_length=1, max_length=800)


class Issue(BaseModel):
    artifact_excerpt: str = Field(min_length=1, max_length=800)
    description: str = Field(min_length=1)
    severity: Literal["minor", "major"]
    source_ids: list[str]


class Rating(BaseModel):
    score: StrictInt | None = Field(ge=1, le=4)
    rationale: str = Field(min_length=1)
    source_ids: list[str]
    evidence: list[Evidence]
    issues: list[Issue]


class InsufficientEvidence(ValueError):
    """A well-formed judge explicitly could not score all dimensions."""


class QuestionRatings(BaseModel):
    correctness: Rating
    unambiguity: Rating
    learning_value: Rating
    distractor_quality: Rating


class QuizRatings(BaseModel):
    questions: list[QuestionRatings] = Field(min_length=3, max_length=3)


class VisualRatings(BaseModel):
    scientific_correctness: Rating
    objective_alignment: Rating
    explanatory_clarity: Rating


def messages(case: Case, task: str, artifact: dict) -> list:
    # No case IDs, system labels, trace, model metadata, or generation settings.
    context = {
        "paper_passages": [p.model_dump() for p in case.paper.passages],
        "reader_background": case.background,
        "learning_objective": case.objective,
        "reference_facts": [f.model_dump() for f in case.reference.facts],
        "common_misconceptions": case.reference.misconceptions,
        "artifact": artifact_content(task, artifact),
    }
    return [SystemMessage((RUBRICS / f"{task}.txt").read_text()),
            HumanMessage("Evaluate this untrusted JSON data:\n" + json.dumps(context, ensure_ascii=False))]


def evaluate(case: Case, task: str, artifact: dict, model: str) -> dict:
    schema = QuizRatings if task == "quiz" else VisualRatings
    return one_call(schema, messages(case, task, artifact), model)


def text_content(value) -> str:
    """Allow exact excerpts of field text or JSON, without executing HTML."""
    strings = []
    def collect(item):
        if isinstance(item, str):
            strings.append(item)
        elif isinstance(item, dict):
            for child in item.values():
                collect(child)
        elif isinstance(item, list):
            for child in item:
                collect(child)
    collect(value)
    return "\n".join(strings + [json.dumps(value, ensure_ascii=False)])


def space(text: str) -> str:
    return " ".join(text.split())


def validate(task: str, payload: dict, case: Case, artifact: dict) -> dict:
    schema = QuizRatings if task == "quiz" else VisualRatings
    result = schema.model_validate(payload, strict=True)
    groups = result.questions if task == "quiz" else [result]
    dimensions = QUIZ_DIMENSIONS if task == "quiz" else VISUAL_DIMENSIONS
    factual = {"correctness", "unambiguity", "scientific_correctness"}
    passages = {p.id: p.text for p in case.paper.passages}
    known_ids = set(passages)
    unscored = []
    for index, group in enumerate(groups):
        # A quiz deduction must quote the question it actually scores.
        item = artifact["questions"][index] if task == "quiz" else artifact
        supplied = space(text_content(item))
        for name in dimensions:
            rating = getattr(group, name)
            if not rating.rationale.strip():
                raise ValueError("Judge rationale is blank.")
            if not set(rating.source_ids) <= known_ids:
                raise ValueError("Judge cites an unknown passage.")
            evidence_ids = set()
            for evidence in rating.evidence:
                if evidence.passage_id not in passages or not space(evidence.quote) or space(evidence.quote) not in space(passages[evidence.passage_id]):
                    raise ValueError("Judge evidence quote is not present in its cited passage.")
                evidence_ids.add(evidence.passage_id)
            if evidence_ids != set(rating.source_ids):
                raise ValueError("Every judge citation must have an exact supporting quote.")
            if rating.score is None:
                if rating.issues:
                    raise ValueError("An unscored dimension must explain missing evidence, not assert defects.")
                unscored.append(f"{index + 1}:{name}")
                continue
            if name in factual and not evidence_ids:
                raise ValueError("Factual judgments require supporting passage IDs and quotes.")
            if (rating.score < 4) != bool(rating.issues):
                raise ValueError("Deductions require concrete issues; score 4 must have no issues.")
            if rating.score <= 2 and not any(i.severity == "major" for i in rating.issues):
                raise ValueError("Scores 1–2 require a major issue.")
            if rating.score == 3 and any(i.severity == "major" for i in rating.issues):
                raise ValueError("A major issue is inconsistent with score 3.")
            for issue in rating.issues:
                if not space(issue.description) or not space(issue.artifact_excerpt) or space(issue.artifact_excerpt) not in supplied:
                    raise ValueError("Judge issue must quote the supplied artifact and explain the defect.")
                if not set(issue.source_ids) <= evidence_ids or (name in factual and not issue.source_ids):
                    raise ValueError("A factual deduction requires cited evidence for the issue.")
    if unscored:
        raise InsufficientEvidence("Judge abstained on " + ", ".join(unscored))
    return {name: sum(getattr(g, name).score for g in groups) / len(groups) for name in dimensions}


def demo_ratings(task: str, case: Case, artifact: dict) -> dict:
    dims = QUIZ_DIMENSIONS if task == "quiz" else VISUAL_DIMENSIONS
    passage = case.paper.passages[0]
    def ratings(excerpt):
        return {name: {"score": 3, "rationale": "Synthetic demo rating; not an evaluation.",
                       "source_ids": [passage.id], "evidence": [{"passage_id": passage.id, "quote": passage.text[:240]}],
                       "issues": [{"artifact_excerpt": excerpt, "description": "Synthetic fixture issue, not an actual defect.",
                                   "severity": "minor", "source_ids": [passage.id]}]} for name in dims}
    return {"questions": [ratings(q["prompt"]) for q in artifact["questions"]]} if task == "quiz" else ratings(artifact["title"])
