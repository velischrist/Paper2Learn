"""Independent structural checks. Passing does not establish factual accuracy."""

import unicodedata

from pydantic import BaseModel, Field, StrictInt, ValidationError


# Freeze the benchmark contract independently of the agent's validators. A
# teammate weakening an app validator must not weaken its evaluation too.
class QuestionContract(BaseModel):
    prompt: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_option: StrictInt = Field(ge=0, le=3)
    explanation: str
    source_ids: list[str] = Field(default_factory=list)


class QuizContract(BaseModel):
    title: str
    questions: list[QuestionContract] = Field(min_length=3, max_length=3)


class VisualContract(BaseModel):
    title: str
    caption: str
    html: str
    source_ids: list[str] = Field(default_factory=list)


def normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split()).casefold()


def check_artifact(task: str, artifact: dict, known_ids: set[str]) -> dict:
    if task not in {"quiz", "visual"}:
        raise ValueError("Unknown evaluation task.")
    schema = QuizContract if task == "quiz" else VisualContract
    problems = []
    try:
        parsed = schema.model_validate(artifact, strict=True)
    except ValidationError as exc:
        return {"status": "fail", "problems": [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]}
    if not parsed.title.strip():
        problems.append("Title is empty.")
    entries = parsed.questions if task == "quiz" else [parsed]
    prompts = []
    for index, entry in enumerate(entries, 1):
        if not set(entry.source_ids) <= known_ids:
            problems.append(f"Item {index}: unknown passage ID.")
        if task == "quiz":
            prompts.append(normalized(entry.prompt))
            if not entry.prompt.strip() or not entry.explanation.strip():
                problems.append(f"Question {index}: empty prompt or explanation.")
            options = [normalized(option) for option in entry.options]
            if not all(options) or len(set(options)) != 4:
                problems.append(f"Question {index}: options must be nonempty and distinct after normalization.")
        elif not entry.html.strip() or not entry.caption.strip():
            problems.append("Visual HTML and caption must be nonempty.")
    if len(prompts) != len(set(prompts)):
        problems.append("Repeated question after normalization.")
    return {"status": "fail" if problems else "pass", "problems": problems}
