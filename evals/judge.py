"""Blinded, text-only judgments with validated scores and evidence references."""

import json
from pathlib import Path
from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field, StrictInt

from app import models
from .common import Case, artifact_content

RUBRICS = Path(__file__).parent / "rubrics"
QUIZ_DIMENSIONS = ("correctness", "unambiguity", "learning_value", "distractor_quality")
VISUAL_DIMENSIONS = ("scientific_correctness",)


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
    model_config = {"extra": "forbid"}

    scientific_correctness: Rating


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


JUDGE_MAX_OUTPUT_TOKENS = 8000
MAX_REPAIRS = 2
EVIDENCE_INSTRUCTIONS = """Evidence consistency checklist:
- In EACH rating, source_ids must equal the unique passage_id values in THAT rating's evidence. Do not list extra sources without quoting them.
- Copy short contiguous quotes exactly from the specified passage; do not join fragments, paraphrase, or assign a quote to a nearby passage.
- Correctness, unambiguity, and scientific_correctness require evidence even for score 4.
- For learning_value and distractor_quality, use source_ids=[] and evidence=[] unless a source is needed. Artifact-based deductions still require issues.
- Each factual issue must cite at least one source_id already quoted in that rating's evidence.
- Copy issue artifact_excerpt exactly from the relevant question (or visual). Keep quotes short and rationales concise.
- Explicitly abstain with score=null if the supplied evidence cannot support a judgment. Never manufacture evidence to satisfy validation.
"""


def judge_call(schema: dict, context: list, model: str) -> dict:
    # Judge-only output allowance; generator settings and fingerprints stay intact.
    client = models.build_model(model, models.SPECIALIST_TIMEOUT_SECONDS, 0, JUDGE_MAX_OUTPUT_TOKENS)
    reply = client.with_structured_output(schema, method="json_schema", include_raw=True).invoke(context)["raw"]
    return models.parse_json_object(reply.text)


def evaluate(case: Case, task: str, artifact: dict, model: str) -> dict:
    schema = QuizRatings if task == "quiz" else VisualRatings
    context = messages(case, task, artifact)
    context[0] = SystemMessage(context[0].content + "\n\n" + EVIDENCE_INSTRUCTIONS)
    # Keep shared definitions as references; expanding classes exceeds the provider grammar limit.
    for attempt in range(MAX_REPAIRS + 1):
        payload = judge_call(schema.model_json_schema(), context, model)
        try:
            parsed = schema.model_validate(payload, strict=True)
            groups = parsed.questions if task == "quiz" else [parsed]
            dimensions = QUIZ_DIMENSIONS if task == "quiz" else VISUAL_DIMENSIONS
            if any(getattr(group, name).score is None for group in groups for name in dimensions):
                return payload
            validate(task, payload, case, artifact)
            return payload
        except InsufficientEvidence:
            return payload  # An honest abstention must never trigger pressure to score.
        except ValueError as exc:
            if attempt == MAX_REPAIRS:
                return payload  # Worker retains the final invalid reply and diagnostic.
            context.extend([
                AIMessage(json.dumps(payload, ensure_ascii=False)),
                HumanMessage("Your judgment failed mechanical validation: " + str(exc) +
                             "\nCorrect the evidence/schema inconsistency and check ALL ratings against the checklist. "
                             "Return the complete judgment. Keep defensible scores; do not change scores merely to pass validation. "
                             "Abstain if evidence is missing. The original source and artifact remain the only evidence."),
            ])
    raise AssertionError("Unreachable")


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
    errors = []
    for index, group in enumerate(groups):
        # A quiz deduction must quote the question it actually scores.
        item = artifact["questions"][index] if task == "quiz" else artifact
        supplied = space(text_content(item))
        for name in dimensions:
            try:
                rating = getattr(group, name)
                def invalid(message):
                    return ValueError(f"Question {index + 1}, {name}: {message}")
                if not rating.rationale.strip():
                    raise invalid("Judge rationale is blank.")
                if not set(rating.source_ids) <= known_ids:
                    raise invalid("Judge cites an unknown passage.")
                evidence_ids = set()
                for evidence in rating.evidence:
                    if evidence.passage_id not in passages or not space(evidence.quote) or space(evidence.quote) not in space(passages[evidence.passage_id]):
                        raise invalid(f"Judge evidence quote is not present in its cited passage {evidence.passage_id}: {evidence.quote!r}.")
                    evidence_ids.add(evidence.passage_id)
                if evidence_ids != set(rating.source_ids):
                    raise invalid(f"Every judge citation must have an exact supporting quote. source_ids={rating.source_ids}; quoted passage_ids={sorted(evidence_ids)}.")
                if rating.score is None:
                    if rating.issues:
                        raise invalid("An unscored dimension must explain missing evidence, not assert defects.")
                    unscored.append(f"{index + 1}:{name}")
                    continue
                if name in factual and not evidence_ids:
                    raise invalid("Factual judgments require supporting passage IDs and quotes.")
                if (rating.score < 4) != bool(rating.issues):
                    raise invalid("Deductions require concrete issues; score 4 must have no issues.")
                if rating.score <= 2 and not any(i.severity == "major" for i in rating.issues):
                    raise invalid("Scores 1–2 require a major issue.")
                if rating.score == 3 and any(i.severity == "major" for i in rating.issues):
                    raise invalid("A major issue is inconsistent with score 3.")
                for issue in rating.issues:
                    if not space(issue.description) or not space(issue.artifact_excerpt) or space(issue.artifact_excerpt) not in supplied:
                        raise invalid("Judge issue must quote the supplied artifact and explain the defect.")
                    if not set(issue.source_ids) <= evidence_ids or (name in factual and not issue.source_ids):
                        raise invalid("A factual deduction requires cited evidence for the issue.")
            except ValueError as exc:
                errors.append(str(exc))
    if errors:
        raise ValueError("\n".join(errors))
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
