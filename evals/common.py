"""Small, explicit dataset and result contracts."""

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, Field, model_validator

from app.schemas import Paper


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read(path: Path):
    return json.loads(path.read_text())


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


class Fact(BaseModel):
    text: str = Field(min_length=1)
    source_ids: list[str] = Field(min_length=1)


class Reference(BaseModel):
    """Optional source-grounded notes; the paper itself is the judge's evidence."""

    facts: list[Fact] = Field(default_factory=list)
    misconceptions: list[str] = Field(default_factory=list)


class Case(BaseModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    paper: Paper
    background: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    reference: Reference = Field(default_factory=Reference)

    @model_validator(mode="after")
    def check_references(self):
        if not self.background.strip() or not self.objective.strip():
            raise ValueError("Reader background and objective must be nonempty.")
        ids = [p.id for p in self.paper.passages]
        if not ids or len(ids) != len(set(ids)):
            raise ValueError("Paper passages must be nonempty and have unique IDs.")
        if any(not p.text.strip() or not 1 <= p.page <= self.paper.page_count for p in self.paper.passages):
            raise ValueError("Passages need text and a valid page number.")
        for fact in self.reference.facts:
            if not fact.text.strip():
                raise ValueError("Reference facts must be nonempty.")
            if not set(fact.source_ids) <= set(ids):
                raise ValueError("Reference fact cites an unknown passage.")
        return self


class Dataset(BaseModel):
    fixture: bool = False
    cases: list[Case] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_cases(self):
        if len({c.id for c in self.cases}) != len(self.cases):
            raise ValueError("Case IDs must be unique.")
        papers = {}
        for case in self.cases:
            content = digest(case.paper.model_dump())
            if case.paper.id in papers and papers[case.paper.id] != content:
                raise ValueError("Cases with the same paper ID must use identical paper content.")
            papers[case.paper.id] = content
        return self


def load_dataset(path: Path, demo: bool = False) -> Dataset:
    payload = read(path)
    for case in payload["cases"]:
        if isinstance(case["paper"], str):
            case["paper"] = read(path.parent / case["paper"])
    dataset = Dataset.model_validate(payload)
    if not demo:
        if dataset.fixture:
            raise ValueError("Synthetic fixtures are for --demo only; supply the team's papers.")
        if any(c.objective.startswith("REPLACE ") or any(f.text.startswith("REPLACE ") for f in c.reference.facts) for c in dataset.cases):
            raise ValueError("Replace unfinished templates with concrete objectives and any optional reference facts.")
    return dataset


def artifact_content(task: str, value: dict) -> dict:
    """Remove app IDs before blind judging; preserve malformed baseline outputs."""
    keys = ("title", "questions") if task == "quiz" else ("title", "caption", "html", "source_ids")
    result = {k: value[k] for k in keys if k in value}
    if isinstance(result.get("questions"), list):
        result["questions"] = [
            {k: v for k, v in q.items() if k != "id"} if isinstance(q, dict) else q
            for q in result["questions"]
        ]
    return result
