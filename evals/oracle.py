"""Fixed, free reference artifacts; not a scientific or LLM-quality oracle."""

from pathlib import Path

from .common import digest, load_dataset, read

FIXTURES = Path(__file__).with_name("oracle")
DATASET = FIXTURES / "dataset.json"


def check_case(case):
    expected = load_dataset(DATASET, demo=True).cases[0]
    if case.model_dump() != expected.model_dump():
        raise ValueError("The free oracle only supports its pinned synthetic case.")


def artifact(case, kind):
    check_case(case)
    if kind == "quiz":
        return read(FIXTURES / "quiz.json")
    if kind == "visual":
        return {"title": "A toy affine transform", "caption": "The multiplier 2 sets the change per input unit; 1 sets the output at zero. These are illustrative values, not experimental results.",
                "html": (FIXTURES / "visual.html").read_text(), "source_ids": ["p1"]}
    raise ValueError("Unknown oracle task.")


def ratings(case, kind):
    """An explicitly synthetic full-credit reply, passed through judge.validate."""
    from .judge import QUIZ_DIMENSIONS, VISUAL_DIMENSIONS
    check_case(case)
    dimensions = QUIZ_DIMENSIONS if kind == "quiz" else VISUAL_DIMENSIONS
    group = {d: {"score": 4, "rationale": "Fixed oracle response for testing the scoring contract; not an LLM assessment.",
                 "source_ids": ["p1"], "evidence": [{"passage_id": "p1", "quote": case.paper.passages[0].text}],
                 "issues": []} for d in dimensions}
    return {"questions": [group, group, group]} if kind == "quiz" else group


def outcome(spec, generated, details, rewards):
    """Require actual verifier success; unavailable math/controls cannot pass."""
    checks = {
        "fixed_artifact": generated.get("artifact_hash") == digest(artifact(spec.case, spec.kind)),
        "generated": rewards["generated"] == 1,
        "structural": rewards["valid"] == 1,
        "judge_contract": rewards.get("oracle_judge_contract_pass") == 1,
    }
    if spec.kind == "visual":
        rendered = details.get("render", {})
        for name in ("load", "scripts", "nonblank", "overflow", "math", "controls"):
            checks[name] = rendered.get("checks", {}).get(name) == "pass"
        events = rendered.get("interactions", [])
        checks["all_control_states"] = all(
            len([e for e in events if e["width"] == width and e["status"] == "exercised" and e.get("observable_dom_change")]) == 8
            for width in (700, 360))
        checks["screenshots"] = len(rendered.get("screenshots", [])) == 20
    return {"status": "pass" if all(checks.values()) else "fail", "checks": checks}
