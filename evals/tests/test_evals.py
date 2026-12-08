from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage
from playwright.sync_api import Error

from evals import adapter, judge, render
from evals.__main__ import main, prepare
from evals.checks import check_artifact
from evals.common import digest, load_dataset, read, write


def quiz(case):
    return adapter.demo_artifact(case, "quiz")


@pytest.mark.parametrize("mutation", [
    lambda q: q["questions"].pop(),
    lambda q: q["questions"][0]["options"].pop(),
    lambda q: q["questions"][0].update(correct_option=4),
    lambda q: q["questions"][0].update(correct_option=-1),
    lambda q: q["questions"][0].update(correct_option=True),
    lambda q: q["questions"][0].update(correct_option="0"),
    lambda q: q["questions"][0].update(correct_option=0.0),
    lambda q: q["questions"][0].update(explanation="  "),
    lambda q: q["questions"][0].update(prompt="  "),
    lambda q: q["questions"][0].update(source_ids=["unknown"]),
    lambda q: q["questions"][0].update(options=["one", " ONE ", "two", "three"]),
    lambda q: q["questions"][0].update(options=["", "one", "two", "three"]),
    lambda q: q["questions"][1].update(prompt="  " + q["questions"][0]["prompt"].upper()),
])
def test_invalid_quizzes(case, mutation):
    value = quiz(case)
    mutation(value)
    assert check_artifact("quiz", value, {"p1-1"})["status"] == "fail"


def test_valid_quiz_optional_sources_and_missing_shape(case):
    value = quiz(case)
    for q in value["questions"]:
        q.pop("source_ids")
    assert check_artifact("quiz", value, {"p1-1"})["status"] == "pass"
    assert check_artifact("quiz", {}, {"p1-1"})["status"] == "fail"


def test_dataset_validation_and_optional_references(case, tmp_path):
    path = tmp_path / "cases.json"
    payload = {"fixture": True, "cases": [case.model_dump()]}
    write(path, payload)
    with pytest.raises(ValueError, match="Synthetic"):
        load_dataset(path)
    payload["fixture"] = False
    write(path, payload)
    assert len(load_dataset(path).cases) == 1
    reference = payload["cases"][0].pop("reference")
    write(path, payload)
    assert load_dataset(path).cases[0].reference.facts == []
    payload["cases"][0]["reference"] = reference
    payload["cases"][0]["reference"]["facts"][0]["source_ids"] = ["absent"]
    write(path, payload)
    with pytest.raises(ValueError, match="unknown passage"):
        load_dataset(path)


def test_baseline_has_identical_inputs_but_no_references(case):
    messages = adapter.baseline_messages(case, "quiz")
    content = messages[1].content
    assert case.background in content and case.objective in content
    assert all(p.text in content for p in case.paper.passages)
    assert "reference_facts" not in content and "common_misconceptions" not in content
    sentinel = "PRIVATE REFERENCE FACT NEVER SENT"
    altered = case.model_copy(deep=True)
    altered.reference.facts[0].text = sentinel
    assert sentinel not in str(adapter.baseline_messages(altered, "quiz"))
    assert sentinel not in str(adapter.baseline_messages(altered, "visual"))


def test_pipeline_uses_existing_function_without_reference(case, monkeypatch):
    seen = []
    from app.schemas import Quiz
    def fake(paper, background, objective):
        seen.append((paper, background, objective, adapter.models.quiz_model_name()))
        return Quiz.model_validate({**quiz(case), "id": "test", "questions": [dict(q, id=f"q{i}") for i, q in enumerate(quiz(case)["questions"])]})
    monkeypatch.setattr(adapter.generation, "generate_quiz", fake)
    result = adapter.generate(case, "quiz", "paper2learn", "test/model")
    assert seen == [(case.paper, case.background, case.objective, "test/model")]
    assert "id" not in result and "id" not in result["questions"][0]


def test_baseline_is_one_call_even_when_filtered(case, monkeypatch):
    calls = []
    class Fake:
        def with_structured_output(self, schema, **kwargs):
            calls.append((schema, kwargs))
            return self
        def invoke(self, messages):
            return {"raw": AIMessage(content="{}", response_metadata={"finish_reason": "content_filter"})}
    monkeypatch.setattr(adapter.models, "build_model", lambda *args: Fake())
    assert adapter.generate(case, "quiz", "baseline", "test/model") == {}
    assert len(calls) == 1


def test_tracking_repairs_fallback_usage_and_shared_cost(tmp_path):
    fake = FakeMessagesListChatModel(responses=[
        AIMessage(content='{"attempt":1}', response_metadata={"model_name": "test/a"}, usage_metadata={"input_tokens": 10, "output_tokens": 4, "total_tokens": 14}),
        AIMessage(content='{"attempt":2}', response_metadata={"model_name": "test/b"}, usage_metadata={"input_tokens": 20, "output_tokens": 5, "total_tokens": 25}),
    ])
    def operation():
        for model in ("test/a", "test/b"):
            call = adapter.budget.reserve(model, Decimal("0.10"))
            fake.invoke([HumanMessage("Evaluate the source.")])
            adapter.budget.settle(call, "0.02")
        return {"done": True}
    result = adapter.tracked(operation, tmp_path / "tracked")
    assert result["status"] == "complete"
    metrics = result["metrics"]
    assert metrics["calls"] == 2 and metrics["input_tokens"] == 30 and metrics["output_tokens"] == 9
    assert metrics["confirmed_cost_usd"] == 0.04
    assert metrics["response_models"] == ["test/a", "test/b"]
    assert len(read(tmp_path / "tracked/trace.json")) == 2
    assert adapter.budget.status()["spent_usd"] == 0.04


def test_guarded_transport_pipeline_repair_and_baseline_parity(case, tmp_path, monkeypatch):
    """Exercise real structured-output wiring with a fake provider, not fake usage."""
    sent = []
    responses = [quiz(case), {}, quiz(case)]
    def send(**kwargs):
        sent.append(kwargs)
        return {"model": "test/model", "choices": [{"message": {"role": "assistant", "content": json.dumps(responses.pop(0))}, "finish_reason": "stop"}],
                "usage": {"cost": 0.01, "prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60}}
    model = adapter.models.BudgetedChatOpenRouter(model="test/model", max_tokens=32000, disable_streaming=True,
                client=SimpleNamespace(chat=SimpleNamespace(send=send)), openrouter_api_key="fake-test-key")
    price = adapter.budget.Price("test-provider/exact", Decimal("0.000001"), Decimal("0.000002"),
                                100000, 32000, frozenset({"max_tokens", "response_format", "structured_outputs"}))
    monkeypatch.setattr(adapter.models, "build_model", lambda *args: model)
    monkeypatch.setattr(adapter.budget, "model_prices", lambda *args: [price])
    baseline = adapter.tracked(lambda: adapter.generate(case, "quiz", "baseline", "test/model"), tmp_path / "baseline")
    pipeline = adapter.tracked(lambda: adapter.generate(case, "quiz", "paper2learn", "test/model"), tmp_path / "pipeline")
    assert baseline["status"] == pipeline["status"] == "complete"
    assert baseline["metrics"]["calls"] == 1 and pipeline["metrics"]["calls"] == 2
    assert pipeline["metrics"]["confirmed_cost_usd"] == 0.02
    assert pipeline["metrics"]["input_tokens"] == 100
    assert sent[0]["response_format"] == sent[1]["response_format"]
    assert sent[0]["max_tokens"] == sent[1]["max_tokens"]
    assert sent[0]["messages"][1] == sent[1]["messages"][1]
    trace = read(tmp_path / "pipeline/trace.json")
    assert len(trace) == 2 and trace[1]["replies"][0]["model"] == "test/model"
    assert "fake-test-key" not in (tmp_path / "pipeline/trace.json").read_text()


def test_budget_exhaustion_and_uncertain_cost(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "0")
    result = adapter.tracked(lambda: adapter.budget.reserve("test/model", Decimal("0.01")), tmp_path / "blocked")
    assert result["status"] == "blocked" and result["metrics"]["calls"] == 0
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "5")
    def uncertain():
        call = adapter.budget.reserve("test/model", Decimal("0.1"))
        adapter.budget.mark_uncertain(call)
        raise TimeoutError()
    result = adapter.tracked(uncertain, tmp_path / "uncertain")
    assert result["status"] == "failed"
    assert result["metrics"]["uncertain_calls"] == 1 and result["metrics"]["reserved_usd"] == 0.1


@pytest.mark.parametrize("task", ["quiz", "visual"])
def test_judge_contract_and_blinding(case, task):
    artifact = adapter.demo_artifact(case, task)
    prompt = str(judge.messages(case, task, dict(artifact, id="secret-system-id")))
    assert "secret-system-id" not in prompt
    payload = judge.demo_ratings(task, case, artifact)
    assert set(judge.validate(task, payload, case, artifact).values()) == {3.0}
    dimensions = payload["questions"][0] if task == "quiz" else payload
    first = next(iter(dimensions.values()))
    first["source_ids"] = []
    with pytest.raises(ValueError, match="supporting"):
        judge.validate(task, payload, case, artifact)
    first["source_ids"] = ["unknown"]
    with pytest.raises(ValueError, match="unknown"):
        judge.validate(task, payload, case, artifact)
    first["source_ids"] = ["p1-1"]
    first["score"] = 5
    with pytest.raises(ValueError):
        judge.validate(task, payload, case, artifact)


def test_unfinished_usage_is_not_reported_as_total(tmp_path):
    fake = FakeMessagesListChatModel(responses=[AIMessage(content="partial", usage_metadata={"input_tokens": 10, "output_tokens": 2, "total_tokens": 12})])
    def interrupted_second_call():
        first = adapter.budget.reserve("test/model", Decimal("0.1"))
        fake.invoke([HumanMessage("Source")])
        adapter.budget.settle(first, "0.01")
        second = adapter.budget.reserve("test/model", Decimal("0.1"))
        adapter.budget.mark_uncertain(second)
        raise TimeoutError()
    result = adapter.tracked(interrupted_second_call, tmp_path / "tracked")
    assert result["metrics"]["input_tokens"] is None
    assert result["metrics"]["observed_input_tokens"] == 10


def test_measurement_failures():
    bad = {"hasGraphic": False, "textLength": 0, "overflow": 30, "mathErrors": ["Invalid LaTeX"], "svgMath": True}
    problems = render.measure_problems(bad, 360, "initial")
    assert len(problems) == 4


def test_missing_browser_is_not_pass(monkeypatch, tmp_path):
    monkeypatch.setattr(render, "launch", lambda *_: (_ for _ in ()).throw(Error("No browser")))
    assert render.inspect("<svg></svg>", tmp_path)["status"] == "not_evaluated"


def test_worker_crash_and_timeout(monkeypatch, tmp_path):
    import subprocess
    from types import SimpleNamespace
    monkeypatch.setattr(render.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1))
    assert render.check_render("x", tmp_path)["status"] == "not_evaluated"
    monkeypatch.setattr(render.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("worker", 45)))
    assert render.check_render("x", tmp_path)["status"] == "fail"


def test_prepare_uses_real_extraction_without_paid_calls(tmp_path):
    pdf = Path(__file__).resolve().parents[2] / "frontend/e2e/sample-paper.pdf"
    prepare(pdf, tmp_path / "prepared", "example")
    dataset = read(tmp_path / "prepared/cases.json")
    assert len(dataset["cases"]) == 2
    assert read(tmp_path / "prepared/paper.json")["passages"]
    prepared = load_dataset(tmp_path / "prepared/cases.json")
    assert len(prepared.cases) == 2
    assert all(not case.reference.facts for case in prepared.cases)
    assert len({case.objective for case in prepared.cases}) == 2
    for case in prepared.cases:
        for task in ("quiz", "visual"):
            prompt = json.loads(judge.messages(case, task, adapter.demo_artifact(case, task))[1].content.split("\n", 1)[1])
            assert prompt["reference_facts"] == []
            assert prompt["paper_passages"]


def test_review_command_is_removed(tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(["review", "--run", str(tmp_path)])
    assert exc.value.code == 2


