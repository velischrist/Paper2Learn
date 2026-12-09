"""The evidence contract catches malformed judgments, not semantic judge errors."""

import pytest

from evals import adapter, judge, protocol, worker
from evals.checks import check_artifact
from evals.common import read
from evals.tests.test_harbor import spec_for


def rated(case):
    artifact = adapter.demo_artifact(case, "visual")
    payload = judge.demo_ratings("visual", case, artifact)
    return artifact, payload


def test_visual_judge_has_only_scientific_correctness(case, tmp_path, monkeypatch):
    artifact, payload = rated(case)
    assert judge.VISUAL_DIMENSIONS == ("scientific_correctness",)
    assert set(judge.VisualRatings.model_json_schema()["properties"]) == {"scientific_correctness"}
    assert set(payload) == {"scientific_correctness"}
    assert judge.validate("visual", payload, case, artifact) == {"scientific_correctness": 3}
    spec = spec_for(case, "visual")
    generated = worker.generate(spec, "baseline", tmp_path / "agent")
    monkeypatch.setattr(worker.render, "check_render", lambda *args: {"status": "not_evaluated", "checks": {}})
    rewards = worker.verify(spec, generated, tmp_path / "verifier")
    assert {k for k in rewards if k.startswith("score_")} == {"score_scientific_correctness"}
    assert rewards["score_scientific_correctness"] == 3
    assert read(tmp_path / "verifier/evaluation.json")["scores"] == {"scientific_correctness": 3}
    assert judge.QUIZ_DIMENSIONS == ("correctness", "unambiguity", "learning_value", "distractor_quality")
    assert set(judge.QuestionRatings.model_fields) == set(judge.QUIZ_DIMENSIONS)


@pytest.mark.parametrize("removed_dimension", ["objective_alignment", "explanatory_clarity"])
def test_visual_judge_rejects_removed_dimensions(case, removed_dimension):
    artifact, payload = rated(case)
    payload[removed_dimension] = payload["scientific_correctness"]
    with pytest.raises(ValueError, match="Extra inputs"):
        judge.validate("visual", payload, case, artifact)


@pytest.mark.parametrize("mutation", [
    lambda r: r.update(score=True),
    lambda r: r.update(score=4),  # Still asserts a defect.
    lambda r: r.update(issues=[]),  # Deduction without a defect.
    lambda r: r.update(score=1),  # Major deduction supported only by a minor issue.
    lambda r: r["issues"][0].update(severity="major"),  # Score 3 conflicts with major severity.
    lambda r: r["evidence"][0].update(quote="This sentence does not occur in the supplied paper."),
    lambda r: r["evidence"][0].update(passage_id="absent"),
    lambda r: r["issues"][0].update(artifact_excerpt="The artifact never says this."),
    lambda r: r["issues"][0].update(source_ids=[]),
    lambda r: r["issues"][0].update(description="  "),
])
def test_rejects_unsubstantiated_or_inconsistent_deductions(case, mutation):
    artifact, payload = rated(case)
    mutation(payload["scientific_correctness"])
    with pytest.raises(ValueError):
        judge.validate("visual", payload, case, artifact)


def test_full_credit_and_abstention(case):
    artifact, payload = rated(case)
    for rating in payload.values():
        rating.update(score=4, issues=[])
    assert set(judge.validate("visual", payload, case, artifact).values()) == {4}
    payload["scientific_correctness"].update(score=None, rationale="The relevant equation was not extracted.", source_ids=[], evidence=[])
    with pytest.raises(judge.InsufficientEvidence):
        judge.validate("visual", payload, case, artifact)


def test_abstention_not_scored_as_failure_or_success(case, tmp_path, monkeypatch):
    spec = spec_for(case)
    generated = worker.generate(spec, "baseline", tmp_path / "agent")
    payload = judge.demo_ratings("quiz", case, generated["artifact"])
    payload["questions"][0]["correctness"].update(score=None, issues=[], source_ids=[], evidence=[], rationale="Missing source evidence.")
    monkeypatch.setattr(judge, "demo_ratings", lambda *args: payload)
    rewards = worker.verify(spec, generated, tmp_path / "verifier")
    assert rewards["valid"] == 1
    assert rewards["judge_evaluated"] == rewards["comparison_eligible"] == 0
    assert read(tmp_path / "verifier/evaluation.json")["judge_status"] == "insufficient_evidence"
    assert read(tmp_path / "verifier/evaluation.json")["evaluation_protocol"] == protocol.identity()


def test_quiz_issue_must_quote_the_question_it_scores(case):
    artifact = adapter.demo_artifact(case, "quiz")
    payload = judge.demo_ratings("quiz", case, artifact)
    payload["questions"][0]["learning_value"]["issues"][0]["artifact_excerpt"] = artifact["questions"][1]["prompt"]
    with pytest.raises(ValueError, match="supplied artifact"):
        judge.validate("quiz", payload, case, artifact)


def test_structure_does_not_claim_factual_correctness(case):
    artifact = adapter.demo_artifact(case, "quiz")
    # An index can be structurally valid even when it keys an unsupported claim.
    artifact["questions"][0]["correct_option"] = 1
    assert check_artifact("quiz", artifact, {p.id for p in case.paper.passages})["status"] == "pass"


def test_unicode_duplicates(case):
    artifact = adapter.demo_artifact(case, "quiz")
    artifact["questions"][0]["options"] = ["Ａ", "A", "B", "C"]
    assert check_artifact("quiz", artifact, {p.id for p in case.paper.passages})["status"] == "fail"


def test_evaluator_changes_require_explicit_new_export(case, tmp_path):
    spec = spec_for(case)
    generated = worker.generate(spec, "baseline", tmp_path / "agent")
    changed = spec.model_copy(update={"evaluation_hash": "old-evaluator"})
    with pytest.raises(ValueError, match="Evaluator changed"):
        worker.generate(changed, "baseline", tmp_path / "other")
    with pytest.raises(ValueError, match="Evaluator changed"):
        worker.verify(changed, generated, tmp_path / "verifier")


@pytest.mark.parametrize("task", ["quiz", "visual"])
def test_judge_schema_through_budgeted_transport(case, tmp_path, monkeypatch, task):
    import json
    from decimal import Decimal
    from types import SimpleNamespace
    artifact = adapter.demo_artifact(case, task)
    payload = judge.demo_ratings(task, case, artifact)
    sent = []
    def send(**kwargs):
        sent.append(kwargs)
        return {"model": "test/judge", "choices": [{"message": {"role": "assistant", "content": json.dumps(payload)}, "finish_reason": "stop"}],
                "usage": {"cost": 0.01, "prompt_tokens": 50, "completion_tokens": 30, "total_tokens": 80}}
    model = adapter.models.BudgetedChatOpenRouter(model="test/judge", max_tokens=32000, disable_streaming=True,
                client=SimpleNamespace(chat=SimpleNamespace(send=send)), openrouter_api_key="fake-test-key")
    price = adapter.budget.Price("test-provider/exact", Decimal("0.000001"), Decimal("0.000002"),
                                100000, 32000, frozenset({"max_tokens", "response_format", "structured_outputs"}))
    def build(*args):
        model.max_tokens = args[3]
        return model
    monkeypatch.setattr(adapter.models, "build_model", build)
    monkeypatch.setattr(adapter.budget, "model_prices", lambda *args: [price])
    result = adapter.tracked(lambda: judge.evaluate(case, task, artifact, "test/judge"), tmp_path / "judge")
    assert result["status"] == "complete"
    assert len(sent) == result["metrics"]["calls"] == 1
    assert result["metrics"]["confirmed_cost_usd"] == 0.01
    assert set(judge.validate(task, result["artifact"], case, artifact).values()) == {3}
    # Inspect the actual outbound format after LangChain structured-output wiring.
    assert sent[0]["max_tokens"] == 8000
    schema = sent[0]["response_format"]["json_schema"]["schema"]
    assert schema["$defs"]["Rating"]["properties"]["evidence"]["items"] == {"$ref": "#/$defs/Evidence"}
    assert schema["$defs"]["Rating"]["properties"]["issues"]["items"] == {"$ref": "#/$defs/Issue"}
    if task == "quiz":
        assert schema["properties"]["questions"]["items"] == {"$ref": "#/$defs/QuestionRatings"}
        assert all(value == {"$ref": "#/$defs/Rating"}
                   for value in schema["$defs"]["QuestionRatings"]["properties"].values())
    else:
        assert schema["properties"]["scientific_correctness"] == {"$ref": "#/$defs/Rating"}


@pytest.mark.parametrize("task", ["quiz", "visual"])
def test_judge_repairs_validation_with_original_sources(case, monkeypatch, task):
    from copy import deepcopy
    artifact = adapter.demo_artifact(case, task)
    good = judge.demo_ratings(task, case, artifact)
    bad = deepcopy(good)
    rating = bad["questions"][0]["correctness"] if task == "quiz" else bad["scientific_correctness"]
    rating["evidence"] = []
    calls = []
    def call(schema, context, model):
        calls.append(list(context))
        return bad if len(calls) == 1 else good
    monkeypatch.setattr(judge, "judge_call", call)
    assert judge.evaluate(case, task, artifact, "test/judge") == good
    assert len(calls) == 2
    assert calls[1][1] == calls[0][1]  # Full original paper/artifact retained.
    assert "Question 1" in calls[1][-1].content
    assert "quoted passage_ids=[]" in calls[1][-1].content


def test_judge_repairs_are_bounded_and_final_invalid_is_retained(case, monkeypatch):
    artifact, payload = rated(case)
    payload["scientific_correctness"]["evidence"] = []
    calls = []
    monkeypatch.setattr(judge, "judge_call", lambda *args: calls.append(args) or payload)
    assert judge.evaluate(case, "visual", artifact, "test/judge") == payload
    assert len(calls) == 3
    with pytest.raises(ValueError):
        judge.validate("visual", payload, case, artifact)


def test_judge_abstention_is_not_retried(case, monkeypatch):
    artifact, payload = rated(case)
    payload["scientific_correctness"].update(score=None, issues=[], source_ids=[], evidence=[])
    calls = []
    monkeypatch.setattr(judge, "judge_call", lambda *args: calls.append(args) or payload)
    assert judge.evaluate(case, "visual", artifact, "test/judge") == payload
    assert len(calls) == 1


def test_validation_reports_multiple_rating_failures(case):
    artifact = adapter.demo_artifact(case, "quiz")
    payload = judge.demo_ratings("quiz", case, artifact)
    payload["questions"][0]["correctness"]["evidence"] = []
    payload["questions"][2]["unambiguity"]["evidence"] = []
    with pytest.raises(ValueError) as exc:
        judge.validate("quiz", payload, case, artifact)
    assert "Question 1, correctness" in str(exc.value)
    assert "Question 3, unambiguity" in str(exc.value)
