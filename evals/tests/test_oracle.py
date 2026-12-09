"""Free reference agent checks; live LLM quality is deliberately not measured."""

import pytest

from evals import adapter, judge, oracle, protocol, render, tasks, worker
from evals.__main__ import main
from evals.checks import check_artifact
from evals.common import digest, load_dataset, read


def oracle_spec(kind="quiz"):
    case = load_dataset(oracle.DATASET, demo=True).cases[0]
    return tasks.TaskSpec(kind=kind, case=case, demo=True, oracle=True,
                          generator_model="demo", judge_model="demo", fallback_model="demo",
                          generator_hash=tasks.generator_hash(), evaluation_hash=protocol.identity()["sha256"])


def test_oracle_export_is_separate_and_has_no_paid_config(tmp_path):
    destination = tmp_path / "oracle"
    main(["oracle", "--out", str(destination)])
    for kind in ("quiz", "visual"):
        config = read(destination / f"{kind}.json")
        assert len(config["agents"]) == 1
        assert config["agents"][0]["import_path"] == "evals.harbor:OracleAgent"
        spec = tasks.TaskSpec.model_validate(read(destination / "tasks" / kind / "oracle-affine-transform/tests/case.json"))
        assert spec.oracle and spec.demo and not spec.budget_dir
        assert spec.generator_model == spec.judge_model == "demo"


@pytest.mark.parametrize("kind", ["quiz", "visual"])
def test_fixed_artifacts_and_judge_reply_contract(kind):
    spec = oracle_spec(kind)
    artifact = oracle.artifact(spec.case, kind)
    assert check_artifact(kind, artifact, {"p1"})["status"] == "pass"
    assert set(judge.validate(kind, oracle.ratings(spec.case, kind), spec.case, artifact).values()) == {4}
    if kind == "visual":
        assert set(oracle.ratings(spec.case, kind)) == {"scientific_correctness"}


def test_quiz_oracle_uses_real_verifier_without_model_or_ledger(case, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Oracle must not generate, invoke a judge, or access the budget ledger.")
    for module, name in ((adapter, "tracked"), (adapter, "generate"), (adapter, "demo_artifact"),
                         (judge, "evaluate"), (judge, "demo_ratings"), (adapter.budget, "connect")):
        monkeypatch.setattr(module, name, forbidden)
    spec = oracle_spec()
    generated = worker.generate(spec, "oracle", tmp_path / "agent")
    rewards = worker.verify(spec, generated, tmp_path / "verifier")
    assert rewards["oracle_pass"] == rewards["valid"] == rewards["oracle_judge_contract_pass"] == 1
    assert rewards["judge_evaluated"] == rewards["comparison_eligible"] == 0
    assert rewards["generation_calls"] == rewards["judge_calls"] == 0
    assert rewards["generation_confirmed_cost_usd"] == rewards["judge_confirmed_cost_usd"] == 0
    assert all(v == 0 for k, v in rewards.items() if k.startswith("score_"))
    assert read(tmp_path / "verifier/evaluation.json")["judge_source"] == "fixed_oracle_fixture"
    generated["artifact"]["questions"][0]["correct_option"] = 99
    generated["artifact_hash"] = digest(generated["artifact"])
    rewards = worker.verify(spec, generated, tmp_path / "broken")
    assert rewards["valid"] == rewards["oracle_pass"] == 0


def test_oracle_rejects_paid_settings_and_wrong_agent(case, tmp_path):
    spec = oracle_spec()
    with pytest.raises(ValueError, match="free fixture"):
        tasks.TaskSpec.model_validate({**spec.model_dump(), "demo": False})
    with pytest.raises(ValueError, match="free fixture"):
        tasks.TaskSpec.model_validate({**spec.model_dump(), "judge_model": "paid/model"})
    with pytest.raises(ValueError, match="mode must match"):
        worker.generate(spec, "baseline", tmp_path)
    with pytest.raises(ValueError, match="mode must match"):
        worker.generate(spec.model_copy(update={"oracle": False}), "oracle", tmp_path)
    with pytest.raises(ValueError, match="pinned synthetic"):
        oracle.artifact(case, "quiz")


def test_invalid_fixture_judge_does_not_receive_oracle_credit(tmp_path, monkeypatch):
    spec = oracle_spec()
    generated = worker.generate(spec, "oracle", tmp_path / "agent")
    monkeypatch.setattr(oracle, "ratings", lambda *args: {})
    rewards = worker.verify(spec, generated, tmp_path / "verifier")
    assert rewards["valid"] == 1
    assert rewards["oracle_judge_contract_pass"] == rewards["oracle_pass"] == 0


@pytest.mark.parametrize("math_status", ["not_applicable", "not_evaluated", "fail"])
def test_oracle_requires_actual_math_and_control_coverage(tmp_path, monkeypatch, math_status):
    spec = oracle_spec("visual")
    generated = worker.generate(spec, "oracle", tmp_path / "agent")
    monkeypatch.setattr(render, "check_render", lambda *args: {
        "status": "pass", "checks": {"math": math_status, "controls": "not_evaluated"}})
    rewards = worker.verify(spec, generated, tmp_path / "verifier")
    assert rewards["oracle_judge_contract_pass"] == 1
    assert rewards["oracle_pass"] == 0
