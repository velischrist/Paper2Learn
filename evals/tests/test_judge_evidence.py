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


def test_judge_schema_through_budgeted_transport(case, tmp_path, monkeypatch):
    import json
    from decimal import Decimal
    from types import SimpleNamespace
    artifact, payload = rated(case)
    sent = []
    def send(**kwargs):
        sent.append(kwargs)
        return {"model": "test/judge", "choices": [{"message": {"role": "assistant", "content": json.dumps(payload)}, "finish_reason": "stop"}],
                "usage": {"cost": 0.01, "prompt_tokens": 50, "completion_tokens": 30, "total_tokens": 80}}
    model = adapter.models.BudgetedChatOpenRouter(model="test/judge", max_tokens=32000, disable_streaming=True,
                client=SimpleNamespace(chat=SimpleNamespace(send=send)), openrouter_api_key="fake-test-key")
    price = adapter.budget.Price("test-provider/exact", Decimal("0.000001"), Decimal("0.000002"),
                                100000, 32000, frozenset({"max_tokens", "response_format", "structured_outputs"}))
    monkeypatch.setattr(adapter.models, "build_model", lambda *args: model)
    monkeypatch.setattr(adapter.budget, "model_prices", lambda *args: [price])
    result = adapter.tracked(lambda: judge.evaluate(case, "visual", artifact, "test/judge"), tmp_path / "judge")
    assert result["status"] == "complete"
    assert len(sent) == result["metrics"]["calls"] == 1
    assert result["metrics"]["confirmed_cost_usd"] == 0.01
    assert set(judge.validate("visual", result["artifact"], case, artifact).values()) == {3}
